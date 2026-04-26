"""End-to-end tests: full pipeline against local HTML fixtures, dedup verified.

These tests use a real (temporary) SQLite DB and mock:
  1. httpx to return local fixture HTML
  2. Ollama to return deterministic celebrity JSON
"""

import re
from pathlib import Path
from unittest.mock import MagicMock, patch

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine, func
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool

FIXTURES_DIR = Path(__file__).parent / "fixtures" / "e2e_articles"


# ── App with isolated test DB ──────────────────────────────────────────────────

@pytest.fixture(scope="module")
def test_app():
    """Return a TestClient backed by an isolated in-memory SQLite DB.

    StaticPool ensures all connections (create_all, sessions, background threads)
    share the same in-memory database — required for SQLite :memory: to work
    correctly across multiple connections.

    routes.scraper imports SessionLocal at module level (for the background
    thread), so we patch it directly to ensure the thread also uses the test DB.
    """
    test_engine = create_engine(
        "sqlite:///:memory:",
        connect_args={"check_same_thread": False},
        poolclass=StaticPool,
    )
    TestSession = sessionmaker(autocommit=False, autoflush=False, bind=test_engine)

    from utils import database as db_module
    db_module.engine = test_engine
    db_module.SessionLocal = TestSession

    from utils.database import Base
    import models.user  # noqa: F401
    import models.scraper  # noqa: F401
    Base.metadata.create_all(bind=test_engine)

    from main import app
    from utils.database import get_db
    import routes.scraper as scraper_route  # ensure imported before patching

    def override_get_db():
        session = TestSession()
        try:
            yield session
        finally:
            session.close()

    app.dependency_overrides[get_db] = override_get_db
    # Patch the module-level SessionLocal used by the background pipeline thread
    scraper_route.SessionLocal = TestSession

    yield TestClient(app), TestSession

    app.dependency_overrides.clear()
    scraper_route.SessionLocal = db_module.SessionLocal  # restore
    Base.metadata.drop_all(bind=test_engine)


def _mock_httpx_client(site_url: str):
    """Build a mock httpx Client whose responses serve local fixture files."""
    article1 = (FIXTURES_DIR / "article1.html").read_text()
    article2 = (FIXTURES_DIR / "article2.html").read_text()

    homepage_html = """
    <html><body>
      <a href="https://fixturesite.com/news/article1">Article 1</a>
      <a href="https://fixturesite.com/news/article2">Article 2</a>
    </body></html>
    """

    def mock_get(url, **kwargs):
        resp = MagicMock()
        resp.raise_for_status = MagicMock()
        if "article1" in url:
            resp.text = article1
        elif "article2" in url:
            resp.text = article2
        else:
            resp.text = homepage_html
        return resp

    mock_client = MagicMock()
    mock_client.__enter__ = lambda s: s
    mock_client.__exit__ = MagicMock(return_value=False)
    mock_client.get = mock_get
    return mock_client


_MOCK_LLM_RESPONSES = {
    "article1": '[{"name": "Taylor Swift", "category": "Music"}, {"name": "Beyoncé", "category": "Music"}, {"name": "LeBron James", "category": "Sports"}]',
    "article2": '[{"name": "Cristiano Ronaldo", "category": "Sports"}, {"name": "Lionel Messi", "category": "Sports"}, {"name": "Taylor Swift", "category": "Music"}, {"name": "Tom Hanks", "category": "Film"}]',
}


def _mock_llm_post(url, json=None, timeout=None, **kwargs):
    prompt = json.get("prompt", "")
    if "Grammy" in prompt or "Beyoncé" in prompt:
        body = _MOCK_LLM_RESPONSES["article1"]
    else:
        body = _MOCK_LLM_RESPONSES["article2"]
    resp = MagicMock()
    resp.raise_for_status = MagicMock()
    resp.json.return_value = {"response": body}
    return resp


# ── Tests ──────────────────────────────────────────────────────────────────────

def test_full_pipeline_populates_celebrities(test_app):
    client, SessionLocal = test_app

    # Add a news site
    r = client.post("/sites", json={"name": "Fixture Site", "url": "https://fixturesite.com"})
    assert r.status_code == 201

    import time

    with (
        patch("utils.scraper.httpx.Client", return_value=_mock_httpx_client("https://fixturesite.com")),
        patch("utils.llm.httpx.post", side_effect=_mock_llm_post),
        patch("utils.scraper.time.sleep"),  # don't actually sleep
    ):
        run_resp = client.post("/scraper/run")
        assert run_resp.status_code == 202
        run_id = run_resp.json()["id"]

        # Poll until run finishes (max 10s in test)
        for _ in range(20):
            status_resp = client.get(f"/scraper/runs/{run_id}")
            if status_resp.json()["status"] != "running":
                break
            time.sleep(0.5)

    assert status_resp.json()["status"] == "done"
    assert status_resp.json()["new_articles"] == 2

    celeb_resp = client.get("/celebrities")
    assert celeb_resp.status_code == 200
    celebrities = celeb_resp.json()
    names = [c["display_name"] for c in celebrities]
    assert "Taylor Swift" in names
    assert "Cristiano Ronaldo" in names

    # Taylor Swift appears in both articles — score should be 2
    taylor = next(c for c in celebrities if c["display_name"] == "Taylor Swift")
    assert taylor["score"] == 2


def test_second_run_produces_zero_new_articles(test_app):
    """Running the scraper again on same articles must not inflate scores."""
    client, SessionLocal = test_app

    # Get scores before second run
    before = {c["display_name"]: c["score"] for c in client.get("/celebrities").json()}

    import time

    with (
        patch("utils.scraper.httpx.Client", return_value=_mock_httpx_client("https://fixturesite.com")),
        patch("utils.llm.httpx.post", side_effect=_mock_llm_post),
        patch("utils.scraper.time.sleep"),
    ):
        run_resp = client.post("/scraper/run")
        assert run_resp.status_code == 202
        run_id = run_resp.json()["id"]

        for _ in range(20):
            status_resp = client.get(f"/scraper/runs/{run_id}")
            if status_resp.json()["status"] != "running":
                break
            time.sleep(0.5)

    assert status_resp.json()["status"] == "done"
    assert status_resp.json()["new_articles"] == 0  # ← dedup working

    after = {c["display_name"]: c["score"] for c in client.get("/celebrities").json()}
    assert before == after  # scores must be identical
