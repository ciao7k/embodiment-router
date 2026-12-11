"""Fixed-endpoint OpenAI Responses adapter with native function calls.

No request is sent unless the project opt-in and API key are both present.
"""
import json
import os
import re
from dataclasses import dataclass, field
from pathlib import Path

import httpx
from dotenv import dotenv_values
from pydantic import ValidationError

from .agent_core import AdapterError
from .agent_models import AgentStatus, ModelAction, ModelFinal, ModelToolCall

RESPONSES_URL = "https://api.openai.com/v1/responses"
DEFAULT_MODEL = "gpt-5.4-mini"
MAX_RESPONSE_BYTES = 64 * 1024
MAX_OUTPUT_TOKENS = 1200

OVERRIDE_PROPERTIES = {
    "min_camera_height_m": {"type": ["number", "null"], "minimum": 0},
    "payload_kg": {"type": ["number", "null"], "minimum": 0},
    "max_height_m": {"type": ["number", "null"], "exclusiveMinimum": 0},
}
OVERRIDES_SCHEMA = {"type": "object", "properties": OVERRIDE_PROPERTIES,
                    "required": list(OVERRIDE_PROPERTIES), "additionalProperties": False}
TOOLS = [
    {"type": "function", "name": "query_hardware", "strict": True,
     "description": "Query the real Relate task requirements, capability providers, and hardware interfaces.",
     "parameters": {"type": "object", "properties": {"task_id": {"type": "string"}},
                    "required": ["task_id"], "additionalProperties": False}},
    {"type": "function", "name": "plan_configuration", "strict": True,
     "description": "Run deterministic graph-backed planning. Budget is capped by the server user request.",
     "parameters": {"type": "object", "properties": {
         "task_id": {"type": "string"}, "overrides": OVERRIDES_SCHEMA,
         "requested_budget": {"type": ["number", "null"], "minimum": 0}},
         "required": ["task_id", "overrides", "requested_budget"], "additionalProperties": False}},
    {"type": "function", "name": "validate_configuration", "strict": True,
     "description": "Validate selected module IDs with deterministic constraints and the user's budget cap.",
     "parameters": {"type": "object", "properties": {
         "task_id": {"type": "string"},
         "module_ids": {"type": "array", "items": {"type": "string"}, "maxItems": 16},
         "overrides": OVERRIDES_SCHEMA},
         "required": ["task_id", "module_ids", "overrides"], "additionalProperties": False}},
]
FINAL_FORMAT = {"type": "json_schema", "name": "embodiment_agent_final", "strict": True,
                "schema": {"type": "object", "properties": {
                    "status": {"type": "string", "enum": ["planned", "needs_clarification", "unsupported"]},
                    "summary": {"type": "string"},
                    "reason": {"type": ["string", "null"],
                               "enum": ["constraints_infeasible", "out_of_scope",
                                        "missing_information", None]},
                    "question": {"type": ["string", "null"]}},
                    "required": ["status", "summary", "question", "reason"],
                    "additionalProperties": False}}


@dataclass(frozen=True)
class LLMSettings:
    provider: str = "disabled"
    model: str = DEFAULT_MODEL
    allow_paid: bool = False
    api_key: str = field(default="", repr=False)


def load_settings(project_root: Path) -> LLMSettings:
    """Read only this project's ignored .env once; process env takes precedence."""
    file_values = dotenv_values(project_root / ".env", interpolate=False)

    def value(name: str, default: str = "") -> str:
        raw = os.environ.get(name, file_values.get(name, default))
        return raw if isinstance(raw, str) else default

    return LLMSettings(provider=value("EMBODIMENT_LLM_PROVIDER", "disabled"),
                       model=value("EMBODIMENT_LLM_MODEL", DEFAULT_MODEL),
                       allow_paid=value("EMBODIMENT_ALLOW_PAID_LLM", "0") == "1",
                       api_key=value("OPENAI_API_KEY"))


class OpenAIResponsesAdapter:
    def __init__(self, settings: LLMSettings, transport: httpx.AsyncBaseTransport | None = None):
        self.settings = settings
        self._transport = transport

    async def status(self) -> AgentStatus:
        reason = "Configuration check only; remote access is verified by individual requests."
        available = True
        if not self.settings.allow_paid:
            available = False
            reason = "Paid API calls are disabled by EMBODIMENT_ALLOW_PAID_LLM"
        elif not self.settings.api_key:
            available = False
            reason = "OPENAI_API_KEY is not configured"
        elif not re.fullmatch(r"[A-Za-z0-9._-]{1,100}", self.settings.model):
            available = False
            reason = "Configured model ID is invalid"
        return AgentStatus(provider="openai_responses", enabled=True, available=available,
                           model=self.settings.model or None, billing_mode="api", reason=reason)

    async def next_action(self, messages: list[dict], *, timeout_s: float,
                          allow_tools: bool) -> ModelAction:
        status = await self.status()
        if not status.available:
            raise AdapterError("provider_unavailable", status.reason)
        inputs = []
        for message in messages:
            role = message["role"]
            if role in {"system", "user"}:
                inputs.append({"role": "developer" if role == "system" else "user",
                               "content": message["content"]})
            elif role == "response_items":
                inputs.extend(message["items"])
            elif role == "assistant_tool_call":
                if not message.get("call_id"):
                    raise AdapterError("malformed_model_output", "Missing function call ID")
                item = {"type": "function_call", "name": message["name"],
                        "arguments": json.dumps(message["arguments"]), "call_id": message["call_id"]}
                if message.get("item_id"):
                    item["id"] = message["item_id"]
                inputs.append(item)
            elif role == "tool":
                if not message.get("call_id"):
                    raise AdapterError("malformed_model_output", "Missing function call ID")
                inputs.append({"type": "function_call_output", "call_id": message["call_id"],
                               "output": message["content"]})
            else:
                raise AdapterError("malformed_model_output", "Unknown conversation item")
        payload = {
            "model": self.settings.model,
            "input": inputs,
            "tools": TOOLS if allow_tools else [],
            "tool_choice": "auto" if allow_tools else "none",
            "parallel_tool_calls": False,
            "text": {"format": FINAL_FORMAT},
            "reasoning": {"effort": "none"},
            "max_output_tokens": MAX_OUTPUT_TOKENS,
            "store": False,
        }
        try:
            async with httpx.AsyncClient(trust_env=False, follow_redirects=False,
                                         timeout=timeout_s, transport=self._transport) as client:
                response = await client.post(RESPONSES_URL, json=payload,
                                             headers={"Authorization": f"Bearer {self.settings.api_key}",
                                                      "Content-Type": "application/json"})
        except httpx.TimeoutException as exc:
            raise AdapterError("model_timeout", "OpenAI request timed out") from exc
        except httpx.HTTPError as exc:
            raise AdapterError("provider_network_error", "OpenAI request failed") from exc
        if response.status_code == 401:
            raise AdapterError("provider_auth", "OpenAI rejected the configured API key")
        if response.status_code == 429:
            raise AdapterError("provider_rate_limit", "OpenAI rate limit or quota reached")
        if response.status_code != 200:
            raise AdapterError("provider_http_error", f"OpenAI returned HTTP {response.status_code}")
        if len(response.content) > MAX_RESPONSE_BYTES:
            raise AdapterError("model_output_too_large", "OpenAI response exceeded 64 KB")
        try:
            body = response.json()
        except ValueError as exc:
            raise AdapterError("malformed_model_output", "OpenAI returned invalid JSON") from exc
        if not isinstance(body, dict):
            raise AdapterError("malformed_model_output", "OpenAI response was not an object")
        if body.get("status") != "completed":
            raise AdapterError("incomplete_model_response", "OpenAI response was not completed")
        output = body.get("output")
        if not isinstance(output, list) or any(not isinstance(item, dict) for item in output):
            raise AdapterError("malformed_model_output", "OpenAI output list is malformed")
        calls = [item for item in output if item.get("type") == "function_call"]
        usage = body.get("usage")
        safe_usage = None
        if isinstance(usage, dict) and all(isinstance(usage.get(key), int) for key in
                                           ("input_tokens", "output_tokens", "total_tokens")):
            safe_usage = {key: usage[key] for key in ("input_tokens", "output_tokens", "total_tokens")}
        response_model = body.get("model") if isinstance(body.get("model"), str) else None
        if len(calls) > 1:
            raise AdapterError("multiple_tool_calls", "OpenAI returned more than one tool call")
        if calls:
            call = calls[0]
            if not allow_tools:
                raise AdapterError("tool_order", "OpenAI called a tool after planning")
            try:
                args = json.loads(call["arguments"])
                if not isinstance(args, dict):
                    raise ValueError("arguments not object")
                if not isinstance(call.get("call_id"), str) or not call["call_id"]:
                    raise ValueError("missing call_id")
                tool = ModelToolCall(name=call["name"], arguments=args,
                                     call_id=call["call_id"], item_id=call.get("id"))
            except (KeyError, ValueError, ValidationError) as exc:
                raise AdapterError("malformed_model_output", "OpenAI function call was malformed") from exc
            return ModelAction(kind="tool", tool=tool, history_items=output,
                               response_model=response_model, usage=safe_usage)
        texts = []
        for item in output:
            if item.get("type") != "message":
                continue
            parts = item.get("content", [])
            if not isinstance(parts, list) or any(not isinstance(part, dict) for part in parts):
                raise AdapterError("malformed_model_output", "OpenAI message content is malformed")
            for part in parts:
                if part.get("type") == "refusal":
                    raise AdapterError("model_refusal", "OpenAI refused the request")
                if part.get("type") == "output_text":
                    texts.append(part.get("text", ""))
        if not texts:
            raise AdapterError("malformed_model_output", "OpenAI returned no final text")
        try:
            final = ModelFinal.model_validate_json("".join(texts))
        except ValidationError as exc:
            raise AdapterError("malformed_model_output", "OpenAI final text failed schema validation") from exc
        return ModelAction(kind="final", final=final, response_model=response_model, usage=safe_usage)
