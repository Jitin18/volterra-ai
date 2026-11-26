"""OpenAI-compatible LLM client with explicit mock mode.

In mock mode no network calls are made; callers must use their deterministic fallback and
label the output accordingly (e.g. ``rationale_source="deterministic_template"``). This module
never fabricates "LLM" output.
"""
from __future__ import annotations

import json
import logging
import time
from dataclasses import dataclass, field

from app.config import get_settings

log = logging.getLogger(__name__)


_WORDS = {w: str(i) for i, w in enumerate("zero one two three four five six seven eight nine ten eleven twelve thirteen fourteen fifteen sixteen seventeen eighteen nineteen twenty".split())}


def numbers_in(text: str) -> set[str]:
    """Digits (commas stripped) plus spelled-out small numbers, so narrative claims can be checked against facts."""
    import re as _re

    nums = {n.replace(",", "") for n in _re.findall(r"\d[\d,]*(?:\.\d+)?", text)}
    nums |= {_WORDS[w.lower()] for w in _re.findall(r"\b[A-Za-z]+\b", text) if w.lower() in _WORDS}
    return nums


def numbers_grounded(text: str, facts: str) -> bool:
    """True when every number stated in ``text`` also appears in ``facts`` (LLM narrative guardrail)."""
    return numbers_in(text) <= numbers_in(facts)


class LLMUnavailable(Exception):
    pass


@dataclass
class LLMCallRecord:
    purpose: str
    model: str
    prompt_tokens: int = 0
    completion_tokens: int = 0
    duration_ms: int = 0
    ok: bool = True
    error: str | None = None

    @property
    def cost_usd(self) -> float:
        s = get_settings()
        return round(self.prompt_tokens / 1000 * s.llm_input_cost_per_1k + self.completion_tokens / 1000 * s.llm_output_cost_per_1k, 6)


@dataclass
class LLMClient:
    calls: list[LLMCallRecord] = field(default_factory=list)

    @property
    def mode(self) -> str:
        return get_settings().effective_llm_mode

    @property
    def is_live(self) -> bool:
        return self.mode == "live"

    def complete_json(self, purpose: str, system: str, user: str, max_tokens: int = 4000) -> dict:
        """Call the LLM and parse a JSON object. Raises LLMUnavailable in mock mode or on failure."""
        if not self.is_live:
            raise LLMUnavailable("LLM mock mode active")
        s = get_settings()
        from openai import OpenAI

        client = OpenAI(api_key=s.llm_api_key, base_url=s.llm_base_url, timeout=s.llm_timeout_s)
        rec = LLMCallRecord(purpose=purpose, model=s.llm_model)
        t0 = time.perf_counter()
        try:
            resp = self._create_with_backoff(client, s, system, user, max_tokens)
            rec.duration_ms = int((time.perf_counter() - t0) * 1000)
            if resp.usage:
                rec.prompt_tokens = resp.usage.prompt_tokens or 0
                rec.completion_tokens = resp.usage.completion_tokens or 0
            content = resp.choices[0].message.content or "{}"
            return json.loads(content)
        except Exception as exc:  # network, auth, JSON
            rec.ok = False
            rec.error = type(exc).__name__  # never log payloads or keys
            rec.duration_ms = int((time.perf_counter() - t0) * 1000)
            log.warning("LLM call failed (%s): %s", purpose, type(exc).__name__)
            raise LLMUnavailable(str(type(exc).__name__)) from exc
        finally:
            self.calls.append(rec)

    @staticmethod
    def _create_with_backoff(client, s, system: str, user: str, max_tokens: int, attempts: int = 3):
        """Retry provider rate limits (HTTP 429) with backoff, honouring Retry-After when present."""
        from openai import RateLimitError

        for attempt in range(attempts):
            try:
                return client.chat.completions.create(
                    model=s.llm_model,
                    messages=[{"role": "system", "content": system}, {"role": "user", "content": user}],
                    temperature=0,
                    max_tokens=max_tokens,
                    response_format={"type": "json_object"},
                    **({"reasoning_effort": s.llm_reasoning_effort} if s.llm_reasoning_effort else {}),
                )
            except RateLimitError as exc:
                if attempt == attempts - 1:
                    raise
                retry_after = getattr(getattr(exc, "response", None), "headers", {}).get("retry-after")
                wait = min(float(retry_after), 20.0) if retry_after else 4.0 * (attempt + 1)
                log.info("LLM rate limited; retrying in %.1fs", wait)
                time.sleep(wait)

    def usage(self) -> dict | None:
        if not self.calls:
            return None
        return {
            "calls": len(self.calls),
            "prompt_tokens": sum(c.prompt_tokens for c in self.calls),
            "completion_tokens": sum(c.completion_tokens for c in self.calls),
            "model": self.calls[-1].model,
        }

    def cost(self) -> float | None:
        if not self.calls:
            return None
        return round(sum(c.cost_usd for c in self.calls), 6)
