"""Test fixtures: isolated SQLite database + checkpoint store per test session (mock LLM mode)."""
from __future__ import annotations

import os
import sys
import tempfile
from pathlib import Path

_TMP = Path(tempfile.mkdtemp(prefix="volterra-test-"))
os.environ["DATABASE_URL"] = f"sqlite:///{_TMP / 'test.db'}"
os.environ["CHECKPOINT_DB_PATH"] = str(_TMP / "checkpoints.db")
os.environ["STORAGE_DIR"] = str(_TMP)
os.environ["LLM_MODE"] = "mock"
sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

import pytest  # noqa: E402

from app.database.session import session_scope  # noqa: E402
from app.graph.runner import reset_runner  # noqa: E402
from app.services.catalog import products_map  # noqa: E402
from app.services.seed import init_db  # noqa: E402
from app.services.workflows import create_workflow, initial_state, load_sample  # noqa: E402


@pytest.fixture(scope="session", autouse=True)
def db_ready():
    init_db()
    yield


@pytest.fixture(scope="session")
def runner():
    return reset_runner(str(_TMP / "checkpoints.db"))


@pytest.fixture(scope="session")
def products():
    with session_scope() as db:
        return products_map(db)


@pytest.fixture
def new_workflow(runner):
    def make(sample: str = "northstar") -> str:
        with session_scope() as db:
            rfp = load_sample(db, sample)
            wf, _ = create_workflow(db, rfp.id)
            st = initial_state(wf)
            wf_id = wf.id
        runner.start(wf_id, st, background=False)
        return wf_id

    return make


@pytest.fixture
def tmp_dir():
    return _TMP
