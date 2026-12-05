"""Smoke test for the Review Console (console/app.py) on synthetic demo data."""

import importlib.util
import sys

import duckdb
import pytest

from connector_eval.types import REPO_ROOT

AppTest = pytest.importorskip("streamlit.testing.v1").AppTest
APP = str(REPO_ROOT / "console" / "app.py")


@pytest.fixture
def demo_db(tmp_path, monkeypatch):
    path = REPO_ROOT / "console" / "seed_demo.py"
    spec = importlib.util.spec_from_file_location("seed_demo", path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    db = module.seed(tmp_path)
    monkeypatch.setattr(sys, "argv", ["app.py", "--db", str(db)])
    return db


def test_console_renders_and_saves_decisions(demo_db):
    at = AppTest.from_file(APP, default_timeout=60).run()
    assert not at.exception
    assert at.title[0].value == "Connector Review Console"
    assert [m.label for m in at.metric][0] == "Level reached"
    assert any(c.language == "yaml" for c in at.code)

    at.checkbox[0].check().run()
    assert any("Review this." in w.value for w in at.warning)

    approve = next(b for b in at.button if b.label == "Approve")
    approve.click().run()
    send = next(b for b in at.button if b.label == "Send to human")
    send.click().run()
    assert not at.exception

    con = duckdb.connect(str(demo_db), read_only=True)
    rows = con.execute("SELECT decision FROM review_decisions ORDER BY decided_at").fetchall()
    con.close()
    assert [r[0] for r in rows] == ["approved", "sent_to_human"]
