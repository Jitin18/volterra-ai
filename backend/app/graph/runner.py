"""Workflow execution: background threads, durable checkpoints, resume and retry."""
from __future__ import annotations

import logging
import sqlite3
import threading
from concurrent.futures import Future, ThreadPoolExecutor
from pathlib import Path

from langgraph.checkpoint.sqlite import SqliteSaver
from langgraph.types import Command

from app.config import get_settings
from app.graph.workflow import STAGES, build_graph
from app.services.events import emit, set_workflow

log = logging.getLogger(__name__)


class WorkflowBusy(Exception):
    pass


class WorkflowRunner:
    def __init__(self, checkpoint_path: str | None = None):
        path = checkpoint_path or get_settings().checkpoint_db_path
        Path(path).parent.mkdir(parents=True, exist_ok=True)
        self._conn = sqlite3.connect(path, check_same_thread=False)
        self.checkpointer = SqliteSaver(self._conn)
        self.graph = build_graph(self.checkpointer)
        self._pool = ThreadPoolExecutor(max_workers=4, thread_name_prefix="wf")
        self._locks: dict[str, threading.Lock] = {}
        self._guard = threading.Lock()

    def _lock(self, wf_id: str) -> threading.Lock:
        with self._guard:
            return self._locks.setdefault(wf_id, threading.Lock())

    @staticmethod
    def config(wf_id: str) -> dict:
        return {"configurable": {"thread_id": wf_id}, "recursion_limit": 80}

    # ------------------------------------------------------------------ public API
    def start(self, wf_id: str, initial_state: dict, background: bool = True) -> Future | None:
        emit(wf_id, "workflow_started", None, "Agentic workflow started", {"llm_mode": initial_state.get("llm_mode")})
        return self._submit(wf_id, initial_state, background)

    def resume(self, wf_id: str, payload: dict, background: bool = True) -> Future | None:
        return self._submit(wf_id, Command(resume=payload), background)

    def retry(self, wf_id: str, background: bool = True) -> Future | None:
        emit(wf_id, "workflow_retry", None, "Retrying from last durable checkpoint")
        return self._submit(wf_id, None, background)

    def is_running(self, wf_id: str) -> bool:
        return self._lock(wf_id).locked()

    def state(self, wf_id: str) -> dict:
        snap = self.graph.get_state(self.config(wf_id))
        return dict(snap.values or {})

    def pending_interrupt(self, wf_id: str) -> dict | None:
        snap = self.graph.get_state(self.config(wf_id))
        interrupts = list(getattr(snap, "interrupts", None) or [])
        if not interrupts:
            for t in snap.tasks or []:
                interrupts.extend(getattr(t, "interrupts", None) or [])
        return interrupts[0].value if interrupts else None

    def next_nodes(self, wf_id: str) -> list[str]:
        snap = self.graph.get_state(self.config(wf_id))
        return list(snap.next or [])

    # ------------------------------------------------------------------ internals
    def _submit(self, wf_id: str, graph_input, background: bool) -> Future | None:
        lock = self._lock(wf_id)
        if not lock.acquire(blocking=False):
            raise WorkflowBusy(f"Workflow {wf_id} is already executing")
        if background:
            return self._pool.submit(self._run_locked, wf_id, graph_input, lock)
        self._run_locked(wf_id, graph_input, lock)
        return None

    def _run_locked(self, wf_id: str, graph_input, lock: threading.Lock) -> None:
        try:
            self._run(wf_id, graph_input)
        finally:
            lock.release()

    def _run(self, wf_id: str, graph_input) -> None:
        cfg = self.config(wf_id)
        try:
            set_workflow(wf_id, status="running", pending_checkpoint=None, error=None)
            self.graph.invoke(graph_input, cfg)
        except Exception as exc:  # node failure — state remains at the last durable checkpoint
            msg = f"{type(exc).__name__}: {exc}"
            log.exception("Workflow %s failed", wf_id)
            set_workflow(wf_id, status="failed", error=msg[:2000])
            emit(wf_id, "workflow_failed", None, msg[:500], {"error": msg[:2000]})
            return
        pending = self.pending_interrupt(wf_id)
        values = self.state(wf_id)
        if pending:
            cp = pending.get("checkpoint")
            set_workflow(wf_id, status="awaiting_approval", current_stage=cp, pending_checkpoint=cp, revision_count=values.get("revision_count", 0))
            emit(wf_id, "awaiting_approval", cp, f"Waiting for human approval: {dict((s[0], s[1]) for s in STAGES).get(cp, cp)}", pending)
            return
        final = values.get("final_status") or ("rejected" if values.get("last_decision") == "reject" else "completed")
        set_workflow(wf_id, status=final, current_stage="end", pending_checkpoint=None, revision_count=values.get("revision_count", 0))
        emit(wf_id, "workflow_completed", None, "Workflow completed" if final == "completed" else "Workflow ended (rejected)", {"status": final})


_runner: WorkflowRunner | None = None
_runner_lock = threading.Lock()


def get_runner() -> WorkflowRunner:
    global _runner
    with _runner_lock:
        if _runner is None:
            _runner = WorkflowRunner()
        return _runner


def reset_runner(checkpoint_path: str | None = None) -> WorkflowRunner:
    global _runner
    with _runner_lock:
        _runner = WorkflowRunner(checkpoint_path)
        return _runner
