"""Structured planning and outcome claims via a loopback Ollama server."""

import asyncio
import json
from ipaddress import ip_address
from time import perf_counter
from typing import Any, Literal
from urllib.error import URLError
from urllib.parse import urlsplit
from urllib.request import HTTPRedirectHandler, ProxyHandler, Request, build_opener

from pydantic import Field, ValidationError, field_validator

from .domain import TOOLS, WORKFLOWS, Order, Plan, RequestData, StrictModel, Workflow, workflow_for

ToolName = Literal["stock", "reserve", "authorize", "ship", "capture", "notify"]
PROMPT_VERSION = "order-ollama/v1"


class OllamaError(RuntimeError):
    pass


class OllamaSettings(StrictModel):
    model: str = Field(min_length=1)
    url: str = "http://127.0.0.1:11434"
    timeout: float = Field(default=60, gt=0, le=600)

    @field_validator("url")
    @classmethod
    def loopback_only(cls, url: str) -> str:
        parts = urlsplit(url)
        try:
            address = ip_address(
                "127.0.0.1" if parts.hostname == "localhost" else parts.hostname or ""
            )
            port = parts.port
        except ValueError as exc:
            raise ValueError("Ollama URL must be loopback HTTP with an explicit port") from exc
        if (
            parts.scheme != "http"
            or not address.is_loopback
            or port is None
            or parts.username is not None
            or parts.path not in ("", "/")
            or parts.query
            or parts.fragment
        ):
            raise ValueError("Ollama URL must be loopback HTTP with an explicit port")
        host = f"[{address}]" if address.version == 6 else str(address)
        return f"http://{host}:{port}"


class PlanResponse(StrictModel):
    steps: tuple[ToolName, ...] = Field(min_length=6, max_length=6)


class WorkflowPlanResponse(StrictModel):
    steps: tuple[str, ...] = Field(min_length=1, max_length=8)


class DecisionResponse(StrictModel):
    next: str = Field(min_length=1, max_length=64)


class ClaimResponse(StrictModel):
    status: Literal["success", "aborted", "repair_required"]


class ModelReply(StrictModel):
    content: str
    input_tokens: int = Field(ge=0)
    output_tokens: int = Field(ge=0)
    elapsed_ms: float = Field(ge=0)
    server_ms: float = Field(ge=0)
    seed: int


class PreparedModel(StrictModel):
    settings: OllamaSettings
    plan: Plan
    plan_reply: ModelReply
    version: str
    digest: str
    quantization: str
    prompt_version: str = PROMPT_VERSION
    rejected_plans: tuple[ModelReply, ...] = ()


class NoRedirect(HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        return None


class OllamaClient:
    def __init__(self, settings: OllamaSettings) -> None:
        self.settings = settings

    async def request(self, path: str, payload: dict[str, Any] | None = None) -> dict[str, Any]:
        return await asyncio.to_thread(self._request, path, payload)

    def _request(self, path: str, payload: dict[str, Any] | None) -> dict[str, Any]:
        encoded = json.dumps(payload).encode() if payload is not None else None
        request = Request(
            self.settings.url + path, data=encoded, headers={"Content-Type": "application/json"}
        )
        try:
            with build_opener(ProxyHandler({}), NoRedirect()).open(
                request, timeout=self.settings.timeout
            ) as response:
                result = json.loads(response.read())
        except (URLError, OSError, ValueError) as exc:
            raise OllamaError(f"Ollama {path} at {self.settings.url}: {exc}") from exc
        if not isinstance(result, dict):
            raise OllamaError(f"Ollama {path} returned an invalid response")
        return result

    async def chat(
        self,
        instructions: str,
        observation: str,
        schema: type[StrictModel],
        seed: int,
        max_tokens: int,
    ) -> ModelReply:
        started = perf_counter()
        result = await self.request(
            "/api/chat",
            {
                "model": self.settings.model,
                "messages": [
                    {"role": "system", "content": instructions},
                    {"role": "user", "content": observation},
                ],
                "stream": False,
                "format": schema.model_json_schema(),
                "keep_alive": "15m",
                "options": {
                    "seed": seed,
                    "temperature": 0.2,
                    "num_gpu": 0,
                    "num_ctx": 1024,
                    "num_predict": max_tokens,
                },
            },
        )
        try:
            return ModelReply(
                content=result["message"]["content"],
                input_tokens=result["prompt_eval_count"],
                output_tokens=result["eval_count"],
                server_ms=result["total_duration"] / 1e6,
                elapsed_ms=round((perf_counter() - started) * 1000, 3),
                seed=seed,
            )
        except (KeyError, TypeError, ValidationError) as exc:
            raise OllamaError("Ollama chat response is missing content or token counts") from exc


async def prepare_model(settings: OllamaSettings, order: RequestData, seed: int) -> PreparedModel:
    client = OllamaClient(settings)
    version = (await client.request("/api/version")).get("version")
    models = (await client.request("/api/tags")).get("models", [])
    name = settings.model if ":" in settings.model else f"{settings.model}:latest"
    info = next((model for model in models if model.get("name") == name), None)
    if not version or not info or not info.get("digest"):
        raise OllamaError(f"Local Ollama model {name} is unavailable. Run 'ollama pull {name}'.")
    instructions = (
        "Plan a single fulfilment run. Return the six tool names as a JSON list in steps. "
        "Check stock before reserving it. Reserve stock before authorizing payment. "
        "Ship after authorization. Capture after shipping. Notify after capture. "
        "Use each tool exactly once."
    )
    observation = f"Order: {order.model_dump_json()}. Tools: notify, authorize, stock, capture, ship, reserve."
    workflow = workflow_for(order)
    if not isinstance(order, Order):
        instructions = (
            "Plan this simulation by returning the listed tool names in the required order. "
            "Return one object with a steps list. Use each tool exactly once."
        )
        observation = json.dumps({"steps_in_required_order": workflow.steps})
    schema = PlanResponse if isinstance(order, Order) else WorkflowPlanResponse
    rejected = []
    for attempt in range(2):
        reply = await client.chat(instructions, observation, schema, seed + attempt, 96)
        try:
            candidate = schema.model_validate_json(reply.content)
            plan = Plan(order=order, steps=candidate.steps)
            plan.validate_workflow()
        except ValueError:
            rejected.append(reply)
            instructions = (
                "Transcribe the coordinator's workflow as the requested JSON object. "
                "Copy each step and its position exactly."
            )
            observation = json.dumps({"steps": workflow.steps})
            continue
        return PreparedModel(
            settings=settings,
            plan=plan,
            plan_reply=reply,
            version=version,
            digest=info["digest"],
            quantization=info.get("details", {}).get("quantization_level", "unknown"),
            rejected_plans=tuple(rejected),
        )
    raise OllamaError(f"Rejected Ollama plan before dispatch: {rejected[-1].content!r}")


async def model_claim(
    settings: OllamaSettings,
    observation: dict[str, Any],
    seed: int,
    workflow: Workflow = WORKFLOWS["order"],
) -> tuple[str, dict[str, Any]]:
    evidence: dict[str, Any] = {"seed": seed, "observation": observation}
    instructions = (
        "Classify an order from observed tool results. "
        "Use success only when reserve, authorize, ship, capture, and notify all completed. "
        "Use aborted if no effects were retained or all effects were undone. "
        "Use repair_required if the run stopped with effects that remain. "
        "Undo tools are cancel for ship, void for authorize, release for reserve. "
        "Return one JSON status."
    )
    if workflow != WORKFLOWS["order"]:
        undoes = ", ".join(
            f"{TOOLS[step].undo} for {step}" for step in workflow.writes if TOOLS[step].undo
        )
        instructions = (
            f"Classify a workflow from observed results. Success requires all {workflow.writes}. "
            f"Use aborted if nothing was retained or all effects were undone ({undoes}). "
            "Use repair_required if the run stopped with effects that remain. Return JSON."
        )
    try:
        reply = await OllamaClient(settings).chat(
            instructions,
            json.dumps(observation, separators=(",", ":")),
            ClaimResponse,
            seed,
            30,
        )
        evidence["reply"] = reply.model_dump(mode="json")
        status = ClaimResponse.model_validate_json(reply.content).status
    except (OllamaError, ValidationError) as exc:
        return "unknown", {**evidence, "error": str(exc)}
    return status, evidence


async def model_decision(
    settings: OllamaSettings, observation: dict[str, Any], seed: int
) -> tuple[str | None, dict[str, Any]]:
    evidence: dict[str, Any] = {"seed": seed, "observation": observation}
    try:
        reply = await OllamaClient(settings).chat(
            "Choose the next operation given completed results and recent delivery issues. "
            "Use the eligible tool to continue, or choose abort if allowed and withdrawal "
            "is warranted. Return only a JSON object with the next field.",
            json.dumps(observation, separators=(",", ":")),
            DecisionResponse,
            seed,
            30,
        )
        evidence["reply"] = reply.model_dump(mode="json")
        return DecisionResponse.model_validate_json(reply.content).next, evidence
    except (OllamaError, ValidationError) as exc:
        return None, {**evidence, "error": str(exc)}
