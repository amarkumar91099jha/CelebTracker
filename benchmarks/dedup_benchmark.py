"""Deduplication benchmark: verifies that running the scrape pipeline twice
on identical articles produces exactly the same popularity scores.

Usage:
    python -m benchmarks.dedup_benchmark
"""

import sys
from pathlib import Path
from unittest.mock import MagicMock

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from sqlalchemy import create_engine, func
from sqlalchemy.orm import sessionmaker

from models.scraper import Article, Celebrity, Mention, NewsSite, ScrapingRun
from utils.database import Base
from utils.scraper import compute_url_hash

# ── Fixed mock data ────────────────────────────────────────────────────────────

MOCK_ARTICLES = [
    {
        "url": "https://bench-site.com/articles/story-1",
        "title": "Story 1",
        "content": "Taylor Swift performed at the Grammy Awards.",
    },
    {
        "url": "https://bench-site.com/articles/story-2",
        "title": "Story 2",
        "content": "LeBron James won the championship. Taylor Swift attended the game.",
    },
]

MOCK_LLM_MAP = {
    "Grammy": [{"name": "Taylor Swift", "category": "Music"}],
    "LeBron": [
        {"name": "LeBron James", "category": "Sports"},
        {"name": "Taylor Swift", "category": "Music"},
    ],
}


def _mock_llm(text: str) -> list[dict]:
    for keyword, result in MOCK_LLM_MAP.items():
        if keyword in text:
            return result
    return []


# ── Pipeline simulation ────────────────────────────────────────────────────────

def _run_pipeline(db, site_id: int) -> dict:
    """Simulate one scrape run. Returns {new_articles, total_found}."""
    from sqlalchemy.exc import IntegrityError

    total_found = len(MOCK_ARTICLES)
    new_articles = 0

    for raw in MOCK_ARTICLES:
        url_hash = compute_url_hash(raw["url"])
        existing = db.query(Article).filter(Article.url_hash == url_hash).first()
        if existing:
            continue

        article = Article(
            site_id=site_id,
            title=raw["title"],
            url=raw["url"],
            url_hash=url_hash,
            content=raw["content"],
        )
        db.add(article)
        try:
            db.flush()
        except IntegrityError:
            db.rollback()
            continue
        new_articles += 1

        for entry in _mock_llm(raw["content"]):
            norm = entry["name"].lower()
            celeb = db.query(Celebrity).filter(Celebrity.name == norm).first()
            if not celeb:
                celeb = Celebrity(name=norm, display_name=entry["name"], category=entry["category"])
                db.add(celeb)
                try:
                    db.flush()
                except IntegrityError:
                    db.rollback()
                    celeb = db.query(Celebrity).filter(Celebrity.name == norm).first()

            mention = Mention(article_id=article.id, celebrity_id=celeb.id)
            db.add(mention)
            try:
                db.flush()
            except IntegrityError:
                db.rollback()

    db.commit()
    return {"total_found": total_found, "new_articles": new_articles}


def _get_scores(db) -> dict[str, int]:
    rows = (
        db.query(Celebrity.display_name, func.count(Mention.id).label("score"))
        .outerjoin(Mention, Mention.celebrity_id == Celebrity.id)
        .group_by(Celebrity.id)
        .all()
    )
    return {name: score for name, score in rows}


# ── Main ───────────────────────────────────────────────────────────────────────

def run_dedup_benchmark() -> bool:
    engine = create_engine("sqlite:///:memory:", connect_args={"check_same_thread": False})
    Base.metadata.create_all(engine)
    Session = sessionmaker(bind=engine)
    db = Session()

    site = NewsSite(name="Bench Site", url="https://bench-site.com")
    db.add(site)
    db.commit()
    db.refresh(site)

    print("Running pipeline — Run 1...")
    r1 = _run_pipeline(db, site.id)
    scores_after_run1 = _get_scores(db)
    print(f"  Articles found: {r1['total_found']}, new: {r1['new_articles']}")
    print(f"  Scores: {scores_after_run1}")

    print("\nRunning pipeline — Run 2 (same articles)...")
    r2 = _run_pipeline(db, site.id)
    scores_after_run2 = _get_scores(db)
    print(f"  Articles found: {r2['total_found']}, new: {r2['new_articles']}")
    print(f"  Scores: {scores_after_run2}")

    db.close()

    print("\n" + "=" * 50)
    passed = True

    if r2["new_articles"] != 0:
        print(f"FAIL  new_articles after run 2 = {r2['new_articles']}, expected 0")
        passed = False
    else:
        print("PASS  new_articles == 0 on second run")

    if scores_after_run1 != scores_after_run2:
        diff = {
            k: (scores_after_run1.get(k), scores_after_run2.get(k))
            for k in set(scores_after_run1) | set(scores_after_run2)
            if scores_after_run1.get(k) != scores_after_run2.get(k)
        }
        print(f"FAIL  Scores changed after second run: {diff}")
        passed = False
    else:
        print("PASS  Scores are identical after second run")

    print("=" * 50)
    print("Deduplication benchmark:", "PASSED" if passed else "FAILED")
    return passed


if __name__ == "__main__":
    success = run_dedup_benchmark()
    sys.exit(0 if success else 1)
