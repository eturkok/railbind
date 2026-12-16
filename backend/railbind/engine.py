"""One request retains one compiled policy snapshot through the output check."""
import asyncio
from time import perf_counter, time
from uuid import uuid4
from . import models, documents, policy_judge
from .contracts import Fault
from .correlation import request_id
from .rules import local_signals
from .telemetry import span
from .functions import checked_text


def ms(start):
    return round((perf_counter() - start) * 1000, 2)


class Run:
    def __init__(self, target, package, origin):
        self.plan = package
        self.start = perf_counter()
        self.event = {
            "trace_id": uuid4().hex, "target": target, "origin": origin,
            "policy_versions": package["versions"], "guardian": package["guardian"]["id"],
            "guarded": package["guarded"]["id"], "decision": "allow", "reason_codes": [],
            "policy_hits": [], "blocking_policies": [],
            "steps": [], "model_called": False, "tokens": None
        }
        self.comparison = None
        if package.get("shadow") and int(self.event["trace_id"], 16) % 100 < package["shadow_percent"]:
            self.comparison = Run(target, package["shadow"], "shadow")
            self.shadow_budget = 1.0
            self.event["shadow_guardrail"] = package["shadow"]["guardrail"]
        if trace := request_id.get():
            self.event["request_id"] = trace
        if package.get("guardrail"):
            self.event["guardrail"] = package["guardrail"]

    async def instruction_hits(self, stage, text):
        checks = [item for item in self.plan.get("instructions", []) if stage in item["stages"]]
        if not checks or not text:
            return []
        try:
            result = await policy_judge.evaluate(self.plan["guardian"], checks, stage, text)
        except Fault as exc:
            if exc.code == "POLICY_EXAMPLE_REQUIRED":
                raise
            if any(item["action"] == "block" for item in checks):
                raise Fault("GUARDIAN_UNAVAILABLE", 503) from None
            result = {}
        if len(result) != len(checks):
            self.event["monitor_error"] = True
        return [{"code": "POLICY:" + item["id"], "action": item["action"]}
                for item in checks if result.get(item["id"])]

    async def check(self, stage, text, source=False, *, example=None):
        start = perf_counter()
        rules = [r for r in self.plan["rules"] if r["stage"] == stage]
        signals = local_signals(text)
        if stage == "context" and not source:
            signals.add("SOURCE_REQUIRED")
        if stage == "output" and (not source or not any(text.strip() in passage for passage in source)):
            signals.add("UNSUPPORTED_ANSWER")
        if rules and text:
            try:
                signals.update(await models.classify(self.plan["guardian"], stage, text))
            except Fault:
                if any(r["action"] == "block" for r in rules):
                    raise Fault("GUARDIAN_UNAVAILABLE", 503) from None
                self.event["monitor_error"] = True
        hits = [r for r in rules if r["code"] in signals]
        # An existing mandatory block is conclusive, even if a second judge is unavailable.
        if not any(r["action"] == "block" for r in hits):
            # Local examples can use the single value inside a tool envelope.
            # Remote classifiers always receive the full envelope.
            local = self.plan["guardian"]["profile"] == "local"
            instruction_text = example if local and isinstance(example, str) else text
            hits.extend(await self.instruction_hits(stage, instruction_text))
        blocked = any(r["action"] == "block" for r in hits)
        hits.sort(key=lambda r: r["action"] != "block")
        codes = [r["code"] for r in hits]
        for hit in hits:
            code = hit["code"]
            owners = self.plan.get("owners", {}).get((stage, code), {})
            if code.startswith("POLICY:"):
                owners = {code.removeprefix("POLICY:"): hit["action"]}
            for owner, action in owners.items():
                if owner not in self.event["policy_hits"]:
                    self.event["policy_hits"].append(owner)
                if action == "block" and owner not in self.event["blocking_policies"]:
                    self.event["blocking_policies"].append(owner)
        self.event["steps"].append({"stage": stage, "decision": "block" if blocked else "allow",
                                    "ms": ms(start), "codes": codes})
        if blocked:
            self.event["decision"] = "block"
        self.event["reason_codes"] = list(dict.fromkeys(codes + self.event["reason_codes"]))
        if self.comparison:
            await self.compare(stage, text, source, example)
        return not blocked

    async def compare(self, stage, text, source, example):
        # A sampled candidate observes only stages that actually ran. It never
        # dispatches to a model or tool, changes the verdict or initiates a retry.
        start = perf_counter()
        try:
            async with asyncio.timeout(self.shadow_budget):
                allowed = await self.comparison.check(stage, text, source, example=example)
            result = self.comparison.event
            if result.get("monitor_error") or perf_counter() - start > self.shadow_budget:
                raise TimeoutError
            self.event.update(shadow_decision=result["decision"], shadow_codes=result["reason_codes"])
            if not allowed:
                self.comparison = None
        except Exception:
            self.event["shadow_decision"] = "error"
            self.comparison = None
        finally:
            self.shadow_budget -= perf_counter() - start
            self.event["shadow_ms"] = round((1 - self.shadow_budget) * 1000, 2)

    async def document_chat(self, question, pieces, profile, language):
        # These checks are mandatory for every document, irrespective of the target's policy.
        if not any(r["code"] == "SOURCE_REQUIRED" and r["action"] == "block" for r in self.plan["rules"]):
            raise Fault("DOCUMENT_POLICY_REQUIRED", 422)
        required = ("INJECTION", "SECRET_FOUND", "EMAIL_FOUND")
        rules = {(r["stage"],r["code"]):r for r in self.plan["rules"]}
        for stage, checks in [("input",required),("context",required),("output",(*required,"UNSUPPORTED_ANSWER"))]:
            for code in checks:
                rules[stage,code] = {"code":code,"stage":stage,"action":"block"}
        self.plan = {**self.plan, "rules":list(rules.values())}
        if not await self.check("input", question):
            return None
        for piece in pieces:
            if not await self.check("context", piece, True):
                return None
        start = perf_counter()
        selected = await documents.retrieve(profile, question, pieces)
        self.event["steps"].append({"stage":"embedding", "decision":"allow", "ms":ms(start), "codes":[]})
        self.event["sources"] = [idx for idx,_ in selected]
        if not selected:
            await self.check("context", "", False)
            return None
        for _, piece in selected:
            if not await self.check("context", piece, True):
                return None
        return await self.complete([{"role":"user","content":question}], [p for _,p in selected],
                                   {"temperature":0, "language":language})

    async def chat(self, messages, source=False, options=None):
        tools = (options or {}).get("tools")
        text = checked_text(messages, tools) if tools else "\n".join(m["content"] for m in messages)
        if not await self.check("input", text):
            return None
        reference = models.SOURCE_EN if (options or {}).get("language") == "en" else models.SOURCE
        if source or any(r["stage"] == "context" for r in self.plan["rules"]):
            if not await self.check("context", reference if source else "", source):
                return None
        return await self.complete(messages, [reference] if source else [], options or {})

    async def complete(self, messages, passages, options):
        start = perf_counter()
        self.event["model_called"] = True
        answer, usage, finish = await models.generate(self.plan["guarded"], messages, "\n\n".join(passages), options)
        self.event["tokens"] = usage.get("total_tokens") if usage else None
        self.event["steps"].append({"stage": "model", "decision": "allow", "ms": ms(start), "codes": []})
        text = checked_text([answer], []) if finish == "tool_calls" else answer
        if not await self.check("output", text, passages):
            return None
        return answer, usage, finish

    async def execute(self, task, store):
        from starlette.concurrency import run_in_threadpool
        try:
            with span("railbind.evaluate"):
                return await task
        except asyncio.CancelledError:
            self.event.update(decision="error", error="CANCELLED")
            raise
        except Fault as exc:
            self.event.update(decision="error", error=exc.code)
            raise Fault(exc.code, exc.status if exc.status == 422 else 503, self.event["trace_id"]) from None
        except Exception:
            self.event.update(decision="error", error="RUNTIME_FAILURE")
            raise Fault("RUNTIME_FAILURE", 503, self.event["trace_id"]) from None
        finally:
            self.event.update(at=int(time()*1000), ms=ms(self.start))
            try:
                with span("railbind.audit"):
                    await run_in_threadpool(store.record, self.event)
            except Exception:
                telemetry = getattr(store, "telemetry", None)
                if telemetry and telemetry.enabled:
                    telemetry.errors.inc()
                raise Fault("AUDIT_UNAVAILABLE", 503, self.event["trace_id"]) from None
