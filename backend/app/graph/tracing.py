"""Agent node wrapper: execution events, structured trace persistence, output validation, retries."""
from __future__ import annotations

import logging
import time
import traceback
from collections.abc import Callable
from dataclasses import dataclass, field
from functools import wraps
from typing import Any

from pydantic import BaseModel, ValidationError

from app.database.session import session_scope
from app.models import AgentTrace, utcnow
from app.services.events import emit, set_workflow
from app.services.llm import LLMClient

log = logging.getLogger(__name__)


class TransientAgentError(Exception):
    """Errors worth retrying (e.g. LLM timeouts, SQLite busy)."""


@dataclass
class AgentContext:
    workflow_id: str
    llm: LLMClient = field(default_factory=LLMClient)
    tool_calls: list[dict] = field(default_factory=list)
    warnings: list[str] = field(default_factory=list)

    def tool(self, name: str, **summary: Any) -> None:
        """Record an observable tool invocation (no secrets / raw document contents)."""
        self.tool_calls.append({"tool": name, **summary, "at": utcnow().isoformat()})


@dataclass
class AgentResult:
    update: dict[str, Any]
    output: dict[str, Any]
    summary: str
    input_summary: dict[str, Any] = field(default_factory=dict)
    validation: list[dict] = field(default_factory=list)
    metrics: dict[str, Any] = field(default_factory=dict)


def agent_node(agent_name: str, node_name: str, input_schema: type[BaseModel] | None, output_schema: type[BaseModel], max_retries: int = 2):
    def deco(fn: Callable[[dict, AgentContext], AgentResult]):
        @wraps(fn)
        def wrapper(state: dict) -> dict:
            wf_id = state["workflow_id"]
            set_workflow(wf_id, status="running", current_stage=node_name, pending_checkpoint=None, error=None)
            emit(wf_id, "agent_started", node_name, f"{agent_name} started", {"agent": agent_name})
            started = utcnow()
            t0 = time.perf_counter()
            attempt = 0
            ctx = AgentContext(wf_id)
            while True:
                try:
                    result = fn(state, ctx)
                    output_schema.model_validate(result.output)
                    if input_schema is not None and result.input_summary:
                        input_schema.model_validate(result.input_summary)
                    break
                except TransientAgentError as exc:
                    attempt += 1
                    if attempt > max_retries:
                        _fail(wf_id, agent_name, node_name, started, t0, ctx, exc, attempt)
                        raise
                    emit(wf_id, "agent_retry", node_name, f"{agent_name} retry {attempt}: {exc}")
                    time.sleep(0.2 * attempt)
                except ValidationError as exc:
                    _fail(wf_id, agent_name, node_name, started, t0, ctx, exc, attempt, schema_error=True)
                    raise
                except Exception as exc:
                    _fail(wf_id, agent_name, node_name, started, t0, ctx, exc, attempt)
                    raise
            duration = int((time.perf_counter() - t0) * 1000)
            with session_scope() as db:
                db.add(AgentTrace(
                    workflow_id=wf_id, agent_name=agent_name, node_name=node_name, status="completed",
                    started_at=started, ended_at=utcnow(), duration_ms=duration,
                    input_schema=input_schema.__name__ if input_schema else None, output_schema=output_schema.__name__,
                    input_summary=result.input_summary, output_summary=_compact(result.output),
                    tool_calls=ctx.tool_calls, validation=result.validation, errors=[], warnings=ctx.warnings,
                    retry_count=attempt, token_usage=ctx.llm.usage(), est_cost_usd=ctx.llm.cost(),
                    llm_mode=ctx.llm.mode, summary=result.summary,
                ))
            emit(wf_id, "agent_completed", node_name, result.summary,
                 {"agent": agent_name, "duration_ms": duration, "metrics": result.metrics, "warnings": ctx.warnings[:10],
                  "validation": [v for v in result.validation if v.get("status") != "ok"][:10], "llm_mode": ctx.llm.mode})
            history = {"node": node_name, "agent": agent_name, "summary": result.summary, "duration_ms": duration, "at": started.isoformat()}
            return {**result.update, "current_stage": node_name, "execution_history": [history]}

        wrapper.agent_name = agent_name  # type: ignore[attr-defined]
        return wrapper

    return deco


def _compact(output: dict) -> dict:
    """Keep traces readable: truncate long lists."""
    out = {}
    for k, v in output.items():
        if isinstance(v, list) and len(v) > 12:
            out[k] = v[:12] + [f"... {len(v) - 12} more"]
        else:
            out[k] = v
    return out


def _fail(wf_id, agent_name, node_name, started, t0, ctx: AgentContext, exc: Exception, attempt: int, schema_error: bool = False):
    duration = int((time.perf_counter() - t0) * 1000)
    msg = f"{type(exc).__name__}: {str(exc)[:500]}"
    log.error("Agent %s failed: %s\n%s", agent_name, msg, traceback.format_exc())
    with session_scope() as db:
        db.add(AgentTrace(
            workflow_id=wf_id, agent_name=agent_name, node_name=node_name, status="failed", started_at=started, ended_at=utcnow(),
            duration_ms=duration, output_schema=None, input_summary={}, output_summary={}, tool_calls=ctx.tool_calls,
            validation=[{"check": "output_schema", "status": "failed"}] if schema_error else [],
            errors=[msg], warnings=ctx.warnings, retry_count=attempt, token_usage=ctx.llm.usage(), est_cost_usd=ctx.llm.cost(),
            llm_mode=ctx.llm.mode, summary=f"{agent_name} failed",
        ))
    emit(wf_id, "agent_failed", node_name, f"{agent_name} failed: {msg}", {"agent": agent_name, "error": msg})
