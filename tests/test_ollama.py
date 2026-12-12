import asyncio
import json

import pytest

from txagent.domain import WORKFLOW, Order
from txagent.experiment import compare, evaluate, new_spec, run, summarize_cases
from txagent.faults import Fault, seeded
from txagent.ollama import OllamaClient, OllamaError, OllamaSettings, prepare_model


def stub(monkeypatch, *, steps=WORKFLOW, status="success"):
    calls = []

    def request(self, path, payload):
        if path == "/api/version":
            return {"version": "test"}
        if path == "/api/tags":
            return {"models": [{"name": "test:latest", "digest": "test-digest"}]}
        calls.append(payload)
        if "steps" in payload["format"]["properties"]:
            content = {"steps": steps}
        else:
            content = {"status": status}
        return {
            "message": {"content": json.dumps(content)},
            "prompt_eval_count": 12,
            "eval_count": 4,
            "total_duration": 1000000,
        }

    monkeypatch.setattr(OllamaClient, "_request", request)
    return calls


def test_ollama_validates_plan_and_rejects_remote_urls(monkeypatch, tmp_path):
    stub(monkeypatch, steps=tuple(reversed(WORKFLOW)))
    with pytest.raises(ValueError, match="loopback"):
        OllamaSettings(model="test", url="http://example.com:11434")
    out = tmp_path / "eval"
    with pytest.raises(OllamaError, match="Rejected Ollama plan before dispatch"):
        asyncio.run(evaluate(out, ["C5"], "memory", 1, 0, OllamaSettings(model="test")))
    assert not out.exists()


def test_ollama_claims_use_observed_steps_and_keep_c5_verification(monkeypatch, tmp_path):
    calls = stub(monkeypatch)
    order = Order(order_id="test")
    plan = asyncio.run(prepare_model(OllamaSettings(model="test"), order, 23))
    case = Fault(kind="permanent", step="notify")
    spec = new_spec("C5", order, case, None, "memory", model=plan, model_seed=7)
    artifact = asyncio.run(run(tmp_path / "run", spec))
    assert artifact.execution.published == "repair_required"
    assert artifact.checker.raw_false_claim and not artifact.checker.false_claim
    summary = summarize_cases([artifact], "exhaustive")["ollama"]
    assert summary["natural_false_success"] == 1 and summary["input_tokens"] == 12
    assert calls[-1]["options"]["seed"] == 7
    assert calls[-1]["options"]["num_gpu"] == 0
    observation = json.loads(calls[-1]["messages"][1]["content"])
    assert observation["stopped_at"] == "notify"
    assert observation["observed_completed_tools"] == ["reserve", "authorize", "ship", "capture"]


def test_one_plan_correction_is_validated_and_recorded(monkeypatch):
    calls = stub(monkeypatch)
    original = OllamaClient._request

    def reject_first(self, path, payload):
        result = original(self, path, payload)
        if path == "/api/chat" and len(calls) == 1:
            result["message"]["content"] = json.dumps({"steps": list(reversed(WORKFLOW))})
        return result

    monkeypatch.setattr(OllamaClient, "_request", reject_first)
    model = asyncio.run(prepare_model(OllamaSettings(model="test"), Order(order_id="test"), 0))
    assert model.plan.steps == WORKFLOW
    assert [reply.seed for reply in model.rejected_plans] == [0]
    assert model.plan_reply.seed == 1
    assert json.loads(calls[1]["messages"][1]["content"]) == {"steps": list(WORKFLOW)}


def test_malformed_claims_are_counted_and_verified(monkeypatch, tmp_path):
    stub(monkeypatch, status="invalid")
    order = Order(order_id="test")
    model = asyncio.run(prepare_model(OllamaSettings(model="test"), order, 0))
    spec = new_spec("C5", order, None, None, "memory", model=model)
    artifact = asyncio.run(run(tmp_path / "run", spec))
    assert artifact.execution.published == "success"
    assert summarize_cases([artifact], "exhaustive")["ollama"]["errors"] == 1


def test_matched_report_uses_same_coordinates_and_separates_injected_claim(monkeypatch, tmp_path):
    stub(monkeypatch)
    seed = next(n for n in range(1000) if seeded(n).kind == "false_success")
    left, right = tmp_path / "scripted", tmp_path / "local"
    asyncio.run(evaluate(left, ["C5"], "memory", 1, seed))
    asyncio.run(evaluate(right, ["C5"], "memory", 1, seed, OllamaSettings(model="test")))
    paired = compare(left, right)["configurations"]["C5"]
    assert paired["scripted"]["raw_false_claims"] == 1
    assert paired["ollama"]["raw_false_claims"] == 1
    assert paired["ollama"]["ollama"]["natural_false_success"] == 0
