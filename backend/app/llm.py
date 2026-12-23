"""LLM client: Gemini -> Groq -> Ollama, all through the OpenAI-compatible chat API.

Plain httpx, no provider SDKs. A provider is used only when it is configured.
On a rate limit (429), server error (5xx), timeout or connection error, the next
provider is tried, and every attempt is recorded so the audit log and trace show
which model actually answered.

Agents depend on the small `LLM` protocol, so tests use a fake model and never
touch the network.
"""

from __future__ import annotations

import json
import logging
import re
from dataclasses import dataclass, field
from typing import Any, Protocol

import httpx

from app.config import get_settings
from app.services import observability

log = logging.getLogger(__name__)


class LLMUnavailable(Exception):
    """No provider is configured, or every configured provider failed."""


@dataclass
class ToolCall:
    id: str
    name: str
    arguments: dict[str, Any]
    raw_arguments: str = ""


@dataclass
class ChatResult:
    content: str | None
    tool_calls: list[ToolCall] = field(default_factory=list)
    model: str = "unknown"  # "provider:model", written to audit_logs.model
    attempts: list[str] = field(default_factory=list)  # e.g. ["gemini: HTTP 429", "groq: ok"]

    def assistant_message(self) -> dict:
        """This reply as a message to append to the conversation (needed for tool loops)."""
        msg: dict[str, Any] = {"role": "assistant", "content": self.content or ""}
        if self.tool_calls:
            msg["tool_calls"] = [
                {"id": c.id, "type": "function",
                 "function": {"name": c.name, "arguments": c.raw_arguments or json.dumps(c.arguments)}}
                for c in self.tool_calls
            ]
        return msg


class LLM(Protocol):
    def chat(
        self, messages: list[dict], *, tools: list[dict] | None = None, json_mode: bool = False,
        temperature: float = 0.0, max_tokens: int = 1200,
    ) -> ChatResult: ...

    def describe(self) -> list[str]: ...


@dataclass(frozen=True)
class Provider:
    name: str
    base_url: str
    model: str
    api_key: str | None = None


def configured_providers() -> list[Provider]:
    s = get_settings()
    available = {
        "gemini": Provider("gemini", s.gemini_base_url, s.gemini_model, s.gemini_api_key) if s.gemini_api_key else None,
        "groq": Provider("groq", s.groq_base_url, s.groq_model, s.groq_api_key) if s.groq_api_key else None,
        "ollama": Provider("ollama", s.ollama_base_url, s.ollama_model) if s.ollama_base_url else None,
    }
    order = [p.strip().lower() for p in s.llm_order.split(",") if p.strip()]
    return [available[n] for n in order if available.get(n)]


_RETRYABLE = {408, 409, 429, 500, 502, 503, 504}


class OpenAICompatLLM:
    def __init__(self, providers: list[Provider], timeout: float):
        if not providers:
            raise LLMUnavailable("No LLM provider configured")
        self.providers = providers
        self.timeout = timeout

    def describe(self) -> list[str]:
        return [f"{p.name}:{p.model}" for p in self.providers]

    @observability.observe(name="llm.chat", as_type="generation", record=lambda r: {
        "model": r.model, "attempts": r.attempts, "content": (r.content or "")[:3000],
        "tool_calls": [{"name": c.name, "arguments": c.arguments} for c in r.tool_calls]})
    def chat(self, messages, *, tools=None, json_mode=False, temperature=0.0, max_tokens=1200) -> ChatResult:
        # The system prompt is long and fixed: trace only the conversation part.
        observability.update(input=[m for m in messages if m.get("role") != "system"][-6:],
                             metadata={"json_mode": json_mode, "tools": [t["function"]["name"] for t in tools or []]})
        attempts: list[str] = []
        for p in self.providers:
            try:
                result = self._call(p, messages, tools, json_mode, temperature, max_tokens)
                attempts.append(f"{p.name}: ok")
                result.attempts = attempts
                return result
            except httpx.HTTPStatusError as e:
                code = e.response.status_code
                attempts.append(f"{p.name}: HTTP {code}")
                # 401/403/404 usually mean a bad key or model name for this provider:
                # log it loudly, but still try the next provider.
                level = logging.INFO if code in _RETRYABLE else logging.WARNING
                log.log(level, "LLM %s failed with HTTP %s: %s", p.name, code, e.response.text[:300])
            except (httpx.TimeoutException, httpx.TransportError) as e:
                attempts.append(f"{p.name}: {type(e).__name__}")
                log.info("LLM %s unreachable: %s", p.name, type(e).__name__)
            except (ValueError, KeyError, IndexError) as e:  # malformed response body
                attempts.append(f"{p.name}: bad response")
                log.warning("LLM %s returned an unexpected body: %s", p.name, e)
        raise LLMUnavailable("All LLM providers failed: " + "; ".join(attempts))

    def _call(self, p: Provider, messages, tools, json_mode, temperature, max_tokens) -> ChatResult:
        body: dict[str, Any] = {
            "model": p.model, "messages": messages, "temperature": temperature, "max_tokens": max_tokens,
        }
        if tools:
            body["tools"] = tools
            body["tool_choice"] = "auto"
        if json_mode:
            body["response_format"] = {"type": "json_object"}
        headers = {"Authorization": f"Bearer {p.api_key}"} if p.api_key else {}
        url = f"{p.base_url.rstrip('/')}/chat/completions"
        r = httpx.post(url, json=body, headers=headers, timeout=self.timeout)
        if r.status_code == 400 and json_mode:
            # Some models reject response_format; the prompt still asks for JSON.
            body.pop("response_format")
            r = httpx.post(url, json=body, headers=headers, timeout=self.timeout)
        r.raise_for_status()
        msg = r.json()["choices"][0]["message"]
        calls = []
        for i, c in enumerate(msg.get("tool_calls") or []):
            raw = c["function"].get("arguments") or "{}"
            try:
                args = json.loads(raw) if isinstance(raw, str) else dict(raw)
            except json.JSONDecodeError:
                args = {"__invalid_json__": raw}
            calls.append(ToolCall(id=c.get("id") or f"call_{i}", name=c["function"]["name"],
                                  arguments=args if isinstance(args, dict) else {}, raw_arguments=raw if isinstance(raw, str) else ""))
        return ChatResult(content=msg.get("content"), tool_calls=calls, model=f"{p.name}:{p.model}")


def get_llm() -> LLM | None:
    """FastAPI dependency. None when no provider is configured (tests override this)."""
    providers = configured_providers()
    if not providers:
        return None
    return OpenAICompatLLM(providers, get_settings().llm_timeout)


_FENCE = re.compile(r"^```(?:json)?\s*|\s*```$", re.IGNORECASE)


def parse_json_object(text: str | None) -> dict:
    """Parse the first JSON object in a model reply (tolerates ```json fences and chatter)."""
    if not text:
        raise ValueError("empty reply")
    t = _FENCE.sub("", text.strip())
    try:
        data = json.loads(t)
    except json.JSONDecodeError:
        start, end = t.find("{"), t.rfind("}")
        if start < 0 or end <= start:
            raise ValueError("no JSON object in reply") from None
        data = json.loads(t[start:end + 1])
    if not isinstance(data, dict):
        raise ValueError("reply is not a JSON object")
    return data
