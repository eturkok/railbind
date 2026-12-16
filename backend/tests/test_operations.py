import asyncio
import base64
import io
import json
from pathlib import Path

from fastapi.testclient import TestClient
import httpx
import pytest
from pypdf import PdfWriter

from railbind import documents, models, worker
from railbind.api import create_app
from railbind.contracts import Fault
from railbind.runtime import Runtime
from railbind.store import Store


@pytest.fixture()
def panel(tmp_path):
    with TestClient(create_app(tmp_path / "db", mode="admin")) as client:
        yield client


def state(client):
    res = client.get("/api/state")
    assert res.status_code == 200
    return res.json()["catalog"]


def test_gateway_correlates_immediate_binding_and_rollback(panel):
    original = state(panel)
    binding = dict(original["targets"][0]["active"], policies=["privacy@1"])
    command = {"kind":"bind", "target":"staff-chat", "revision":1, "binding":binding}
    trace = "a20de416-6b94-4217-871a-9f27c06a9884"
    headers = {"X-Request-ID": trace, "X-User":"untrusted", "X-Roles":"guest", "X-Tenant":"other"}
    response = panel.post("/api/action", json=command, headers=headers)
    published = response.json()
    assert response.headers["X-Request-ID"] == trace.replace("-", "")
    assert published["changes"][0]["request_id"] == response.headers["X-Request-ID"]
    assert published["targets"][0]["active"] == binding
    assert published["targets"][1:] == original["targets"][1:]
    assert "pending" not in published and "untrusted" not in response.text
    assert not {"actor", "roles"} & panel.get("/api/state").json()["session"].keys()
    assert panel.post("/api/review", json={}).status_code == 404
    assert panel.post("/api/action", json=command).status_code == 409
    restored = panel.post("/api/action", json={"kind":"rollback", "target":"staff-chat", "revision":2})
    assert restored.json()["targets"] == original["targets"]


def test_atomic_batch(panel):
    original = state(panel)
    new = dict(original["targets"][0]["active"], policies=["privacy@1"])
    command = {"kind":"batch", "targets":["staff-chat","not-found"], "binding":new, "revision":1}
    assert panel.post("/api/action", json=command).status_code == 422
    assert state(panel) == original
    command["targets"] = ["staff-chat","procedure-search"]
    result = panel.post("/api/action", json=command).json()
    assert all(t["active"] == new for t in result["targets"][:2])
    assert result["revision"] == 2


def test_upgrade_preserves_unpublished_data_without_exposing_it(tmp_path):
    path = tmp_path / "catalog"
    db = Store(path)
    old = db.read()
    old["pending"] = [{"id":"unpublished"}]
    old["changes"] = [{"kind":"bind", "actor":"old-user", "author":"other", "request_id":"old-id"}]
    old["models"][0]["secret"] = "RB_SECRET_TEST"
    route = old["targets"][-1]
    route["active"].pop("tool_guardrails")
    route["active"]["tools"] = ["search_documents"]
    route["history"] = [route["active"]]
    with db.connect() as conn:
        conn.execute("UPDATE catalog SET body=? WHERE id=1", (json.dumps(old),))
        conn.execute("INSERT INTO drafts VALUES (?,?,?,?)", ("user", "private", 1, "{}"))
    for _ in range(2):
        upgraded = Store(path)
        data = upgraded.read()
        assert data["revision"] == 2 and "pending" not in data and upgraded.drafts() == []
        assert "secret" not in data["models"][0]
        assert data["changes"] == [{"kind":"bind"}]
        route = data["targets"][-1]
        for binding in [route["active"], *route["history"]]:
            assert binding["tool_guardrails"] == {} and "tools" not in binding
        with upgraded.connect() as conn:
            assert json.loads(conn.execute("SELECT body FROM legacy_catalog").fetchone()[0]) == old
            assert conn.execute("SELECT COUNT(*) FROM drafts").fetchone()[0] == 1


def test_db_cannot_be_shared_between_tenants(tmp_path):
    Store(tmp_path/"db",tenant="tenant-1")
    with pytest.raises(RuntimeError):
        Store(tmp_path/"db",tenant="tenant-2")
    other=Store(tmp_path/"prod",tenant="tenant-2",production=True)
    assert other.read()["targets"]==other.read()["models"]==[]


def test_production_rejects_insecure_settings(monkeypatch,tmp_path):
    monkeypatch.setenv("RB_ENV","production")
    monkeypatch.setenv("RB_TENANT","example")
    for mode in ("admin","all","runtime"):
        with pytest.raises(ValueError):
            create_app(tmp_path/"db",mode)
    with pytest.raises(ValueError,match="PostgreSQL"):
        create_app(tmp_path/"db","runtime")


def test_does_not_log_token_or_prompt(panel):
    panel.headers.update({"Authorization": "Bearer "+"a"*32, "X-Request-ID": "invalid"})
    response=panel.post("/api/test",json={"target":"staff-chat","text":"secret@example.org","revision":1})
    assert response.json()[0]["event"]["decision"]=="block"
    assert response.headers["X-Request-ID"] != "invalid"
    assert response.json()[0]["event"]["request_id"] == response.headers["X-Request-ID"]
    dump=panel.get("/api/state").text
    assert "secret@example.org" not in dump and "a"*32 not in dump


def test_metrics_cover_all_rows_and_retention(tmp_path):
    db=Store(tmp_path/"metrics")
    with db.connect() as conn:
        records=[(str(i),i,json.dumps({"target":"staff-chat" if i%2 else "local-app",
            "decision":"block" if i%2 else "allow","reason_codes":["EMAIL_FOUND"] if i%2 else [], "ms":i}))
            for i in range(1,2101)]
        conn.executemany("INSERT INTO events VALUES (?, ?, ?)",records)
    assert len(db.events())==2000
    data=db.metrics(0,2101,48)
    assert sum(row["total"] for row in data["points"])==data["stats"]["total"]==2100
    assert data["stats"]["p95"]==1995
    assert data["stats"]["reasons"]==[("EMAIL_FOUND",1050)]
    assert data["stats"]["targets"]==2
    assert db.metrics(0,2101,48,"staff-chat")["stats"]["blocked"]==1050
    assert db.expire(101)==100


def test_stale_package_expires(tmp_path,monkeypatch):
    store=Store(tmp_path/"db")
    cache=Runtime(store)
    rev,plans=cache.snapshot()
    assert rev==1
    def down():
        raise RuntimeError
    monkeypatch.setattr(store,"read",down)
    cache._checked-=3
    assert cache.snapshot()==(rev,plans)
    cache._updated-=cache.ttl+1
    with pytest.raises(Fault,match="CATALOG_UNAVAILABLE"):
        cache.snapshot()


def test_external_assets_and_security_headers(panel):
    from re import findall
    res=panel.get("/")
    assert 'lang="en"' in res.text and 'data-theme="light"' in res.text
    assert "script-src 'self';" in res.headers["Content-Security-Policy"]
    assets=findall(r'(?:src|href)="(/assets/[^"]+)"',res.text)
    assert len(assets)==3
    assert "/preferences-" in assets[0] and "/style-" in assets[1] and "/client-" in assets[2]
    for url in assets:
        reply=panel.get(url)
        assert reply.status_code==200 and "immutable" in reply.headers["Cache-Control"]
    assert panel.get("/assets/../railbind/seed.json").status_code==404


def test_scanner_mandatory_and_real_text_parser(monkeypatch):
    monkeypatch.setenv("RB_CLAMD_HOST","scanner")
    async def deny(payload):
        return False
    async def accept(payload):
        return True
    with TestClient(worker.create_worker()) as client:
        monkeypatch.setattr(worker,"scan",deny)
        assert client.post("/extract/txt",content=b"a").status_code==422
        monkeypatch.setattr(worker,"scan",accept)
        assert client.post("/extract/txt",content="Başvuru".encode()).text=="Başvuru"
        assert client.post("/extract/txt",content=b"\x00bad").status_code==422
        assert client.post("/extract/txt",content=b"%PDF-1.7").status_code==422
        assert client.post("/extract/txt",content=b"x"*(5242881)).status_code==413
        assert client.post("/extract/pdf",content=b"bad").status_code==422


def make_pdf(encrypted=False):
    from pypdf.generic import NameObject, DictionaryObject, DecodedStreamObject
    doc=PdfWriter()
    page=doc.add_blank_page(width=300,height=100)
    font=DictionaryObject({NameObject("/Type"):NameObject("/Font"),NameObject("/Subtype"):NameObject("/Type1"),
                           NameObject("/BaseFont"):NameObject("/Helvetica")})
    page[NameObject("/Resources")]=DictionaryObject({NameObject("/Font"):DictionaryObject({NameObject("/F"):font})})
    stream=DecodedStreamObject()
    stream.set_data(b"BT /F 12 Tf 10 50 Td (Five business days) Tj ET")
    page[NameObject("/Contents")]=doc._add_object(stream)
    if encrypted:
        doc.encrypt("test")
    out=io.BytesIO()
    doc.write(out)
    return out.getvalue()


def test_separate_pdf_parser():
    assert b"Five business days" in asyncio.run(worker.parse("pdf",make_pdf()))
    assert asyncio.run(worker.parse("pdf",make_pdf(True))) is None


def test_document_flow_uses_embedding_only_after_all_checks(tmp_path,monkeypatch):
    monkeypatch.setenv("RB_WORKER_URL","https://worker.example.org")
    calls=[]
    async def prepare(trial):
        return base64.b64decode(trial.document).decode()
    async def post(profile,payload):
        calls.append(len(payload["input"]))
        return {"data":[{"index":i,"embedding":[1,0] if "days" in x else [0,1]} for i,x in enumerate(payload["input"])]}
    monkeypatch.setattr(documents,"prepare",prepare)
    monkeypatch.setattr(models,"post",post)
    with TestClient(create_app(tmp_path/"db")) as client:
        model={"id":"vec-test","name":"Vectors","role":"Embedding","profile":"embedding","model":"test",
               "url":"https://vector.example.org","timeout":3000}
        assert client.post("/api/action",json={"kind":"model","revision":1,"model":model}).status_code==200
        calls.clear()
        body={"target":"procedure-search","text":"How many days?","language":"en","revision":2,"file_type":"txt","embedding":"vec-test"}
        def ask(doc):
            trial=dict(body,document=base64.b64encode(doc.encode()).decode())
            return client.post("/api/test",json=trial).json()[0]
        assert ask("safe "*600+"x@example.org")["event"]["decision"]=="block"
        assert not calls
        assert ask("irrelevant")["event"]["model_called"] is False
        result=ask("Five business days")
        assert result["answer"]=="Five business days" and result["event"]["sources"]==[1]
        stored=client.get("/api/state").text
        assert "Five business days" not in stored and "x@example.org" not in stored


def test_file_flow_closed_when_worker_missing(panel):
    assert panel.get("/api/state").json()["session"]["files"] is False
    with pytest.raises(Fault,match="WORKER_UNAVAILABLE"):
        asyncio.run(documents.prepare(None))


def test_post_uses_pinned_ip_and_ignores_redirect(monkeypatch):
    seen=[]
    url="https://service.example.org/v1/embeddings"
    monkeypatch.setenv("RB_ENDPOINTS",json.dumps({url:{"ip":"192.0.2.47","profiles":["embedding"]}}))
    def responder(req):
        seen.append(req)
        return httpx.Response(307,headers={"location":"https://other.example.org"})
    original=httpx.AsyncClient
    monkeypatch.setattr(httpx,"AsyncClient",lambda **kw: original(transport=httpx.MockTransport(responder),**kw))
    profile={"profile":"embedding","url":url,"model":"tiny","timeout":3000}
    with pytest.raises(Fault,match="MODEL_UNAVAILABLE"):
        asyncio.run(models.post(profile,{"input":["Question"]}))
    assert len(seen)==1 and seen[0].url.host=="192.0.2.47"
    assert seen[0].headers["host"]==seen[0].extensions["sni_hostname"]=="service.example.org"
    assert "authorization" not in seen[0].headers


def test_draft_is_shared_and_stale_publication_rolls_back(panel):
    draft={"family":"sample","name":"New policy","rules":[{"code":"EMAIL_FOUND","stage":"input","action":"block"}]}
    stored=panel.post("/api/drafts",json=draft).json()
    assert stored["version"]==1 and state(panel)["revision"]==1
    assert panel.post("/api/drafts",json=draft).status_code==409
    panel.headers["X-User"] = "another"
    assert panel.get("/api/state").json()["drafts"] == [stored]
    assert panel.post("/api/drafts",json=stored).json()["version"]==2
    command=dict(draft,kind="policy",revision=1,draft_version=1)
    assert panel.post("/api/action",json=command).status_code==409
    assert state(panel)["revision"]==1
    command["draft_version"]=2
    assert panel.post("/api/action",json=command).status_code==200
    assert not panel.get("/api/state").json()["drafts"]
    assert state(panel)["policies"][-1]["id"]=="sample@1"


def test_custom_classifier_maps_thresholds_without_code_changes():
    from railbind.contracts import Profile
    profile = Profile(id="corp-guardian",name="Guardian",profile="classifier",model="guardian",role="Guardian",
                      timeout=1200,url="https://gateway.example.org/score",label_field="class",
                      score_field="prob",label_map={"normal":"SAFE","personal":"EMAIL_FOUND","attack":"INJECTION"},
                      thresholds={"INJECTION":0.9},threshold=0.5).model_dump()
    assert models.convert(profile,{"class":"normal"})==set()
    assert models.convert(profile,{"class":"attack","prob":0.75})==set()
    assert models.convert(profile,{"class":"attack","prob":0.94})=={"INJECTION"}
    assert models.convert(profile,{"class":"personal","prob":0.75})=={"EMAIL_FOUND"}
    with pytest.raises(Fault):
        models.convert(profile,{"class":"safe"})


def test_production_previews_require_both_blocking_stages(monkeypatch):
    from railbind.catalog import validate_production

    monkeypatch.setattr(models, 'pinned_ip', lambda _: True)
    plan = {"guardian": {"profile": "classifier"}, "guarded": {"profile": "chat"},
            "rules": [{"action": "block", "stage": "input"}, {"action": "monitor", "stage": "output"}]}
    with pytest.raises(Fault) as rejected:
        validate_production(plan)
    assert rejected.value.code == "MANDATORY_CHECK_REQUIRED"
    plan["rules"][1]["action"] = "block"
    validate_production(plan)
    with pytest.raises(Fault) as rejected:
        validate_production(dict(plan, guardian={"profile": "local"}))
    assert rejected.value.code == "LOCAL_PROFILE_DENIED"


def test_retrieval_pilot_scoring_requires_negative_and_positive_cases(tmp_path):
    import runpy
    script = runpy.run_path(str(Path(__file__).resolve().parents[2] / "scripts/retrieval.py"))
    dataset = tmp_path / "fixtures.jsonl"
    dataset.write_text(json.dumps({"question": "Where?", "document": "article", "expected": [1]}))
    assert list(script["cases"](dataset)) == [("Where?", "article", {1})]
    report = {"questions": 50, "hits": 45, "unrelated": 3, "unrelated_stopped": 3}
    assert script["passed"](report)
    assert not script["passed"](dict(report, hits=44))
    assert not script["passed"](dict(report, unrelated_stopped=2))
    assert not script["passed"](dict(report, unrelated=0, unrelated_stopped=0))
    dataset.write_text(json.dumps({"question": "Where?", "document": "article", "expected": [2]}))
    with pytest.raises(SystemExit):
        list(script["cases"](dataset))


def test_production_checks_each_tool_guardrail(monkeypatch):
    from railbind.catalog import validate_production

    monkeypatch.setattr(models, "pinned_ip", lambda _: "192.0.2.1")
    plan = {"guardian":{"profile":"json-chat"}, "guarded":{"profile":"mcp"},
            "rules":[{"action":"block", "stage":stage} for stage in ("input","output")]}
    override = dict(plan, rules=plan["rules"][:1])
    with pytest.raises(Fault, match="MANDATORY_CHECK_REQUIRED"):
        validate_production(dict(plan, tool_plans={"get_status":override}))
    validate_production(dict(plan, tool_plans={"get_status":plan}))


def test_no_caller_correlation_leaks_between_requests(panel):
    first = panel.get("/api/state", headers={"X-Request-ID": "e"*32})
    second = panel.get("/api/state")
    assert first.headers["x-request-id"] == "e"*32
    assert first.headers["x-request-id"] != second.headers["x-request-id"]
    for header in ("Authorization", "WWW-Authenticate", "Set-Cookie"):
        assert header not in first.headers


def test_deployment_smoke_contract_on_split_asgi_services(tmp_path):
    import runpy

    scripts = Path(__file__).resolve().parents[2] / "scripts"
    db = tmp_path / "split.db"
    with TestClient(create_app(db, "admin")) as admin, TestClient(create_app(db, "runtime")) as runtime:
        runpy.run_path(str(scripts / "smoke.py"))["verify_runtime"](runtime)
        runpy.run_path(str(scripts / "verify-split.py"))["verify_split"](admin, runtime)
