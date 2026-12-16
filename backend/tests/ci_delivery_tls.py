"""Exercise a real loopback HTTPS collector with mandatory client certificates."""
import asyncio
from hashlib import sha256
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import json
from pathlib import Path
import ssl
import subprocess
from threading import Thread

import httpx

from railbind import relay
from railbind.store import Store


def certificates(folder):
    def openssl(*args):
        subprocess.run(["openssl", *args], cwd=folder, check=True, capture_output=True)

    openssl("req", "-x509", "-newkey", "rsa:2048", "-nodes", "-days", "1", "-subj", "/CN=TestCA",
            "-addext", "basicConstraints=critical,CA:TRUE", "-addext", "keyUsage=critical,keyCertSign,cRLSign",
            "-addext", "subjectKeyIdentifier=hash", "-keyout", "ca.key", "-out", "ca.crt")
    for name, purpose in (("server", "serverAuth"), ("client", "clientAuth")):
        openssl("req", "-newkey", "rsa:2048", "-nodes", "-subj", f"/CN={name}",
                "-keyout", name + ".key", "-out", name + ".csr")
        Path(folder, "ext").write_text(
            "subjectAltName=IP:127.0.0.1\nbasicConstraints=critical,CA:FALSE\n"
            "subjectKeyIdentifier=hash\nauthorityKeyIdentifier=keyid:always\n"
            "keyUsage=critical,digitalSignature,keyEncipherment\nextendedKeyUsage=" + purpose + "\n")
        openssl("x509", "-req", "-days", "1", "-in", name + ".csr", "-CA", "ca.crt", "-CAkey",
                "ca.key", "-CAcreateserial", "-extfile", "ext", "-out", name + ".crt")
        openssl("verify", "-x509_strict", "-CAfile", "ca.crt", name + ".crt")


def test_mtls_and_lost_receipt(tmp_path, monkeypatch):
    certificates(tmp_path)
    for variable, name in (("CA", "ca.crt"), ("CERT", "client.crt"), ("KEY", "client.key")):
        monkeypatch.setenv("RB_RELAY_" + variable, str(tmp_path / name))
    attempts = []
    stored = {}

    class Sink(BaseHTTPRequestHandler):
        def do_POST(self):
            assert self.connection.getpeercert()
            body = json.loads(self.rfile.read(int(self.headers["Content-Length"])))
            entry, = body["events"]
            key = entry["id"]
            digest = sha256(entry["payload"].encode()).hexdigest()
            assert key == json.loads(entry["payload"])["event_id"] and digest == entry["sha256"]
            assert stored.setdefault(key, digest) == digest
            attempts.append(key)
            if len(attempts) == 1:
                self.close_connection = True
                return
            self.send_response(200)
            self.end_headers()
            self.wfile.write(json.dumps({"accepted": {key: digest}}).encode())

    store = Store(tmp_path / "relay.db", "pilot", True)
    store.record({"trace_id": "f"*32, "at": 123, "decision": "block"})
    with ThreadingHTTPServer(("127.0.0.1", 0), Sink) as server:
        server_ctx = ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER)
        server_ctx.load_cert_chain(tmp_path / "server.crt", tmp_path / "server.key")
        server_ctx.load_verify_locations(tmp_path / "ca.crt")
        server_ctx.verify_mode = ssl.CERT_REQUIRED
        server.socket = server_ctx.wrap_socket(server.socket, server_side=True)
        thread = Thread(target=server.serve_forever, daemon=True)
        thread.start()
        url = relay.validate_url(f"https://127.0.0.1:{server.server_port}/ingest")

        async def send(ctx):
            async with httpx.AsyncClient(verify=ctx, trust_env=False) as client:
                return await relay.once(store, client, url)

        try:
            for context in (ssl.create_default_context(cafile=tmp_path / "ca.crt"), relay.tls_context()):
                assert asyncio.run(send(context)) == 0
                assert store.audit_status()["pending"] == 1
                with store.connect() as db:
                    db.execute("UPDATE rb_outbox SET due_ms=0")
            assert asyncio.run(send(relay.tls_context())) == 1
            assert store.audit_status()["pending"] == 0
            assert len(stored) == 1 and len(attempts) == 2
        finally:
            server.shutdown()
            thread.join()
