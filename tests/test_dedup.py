"""Deduplication correctness tests using an in-memory SQLite database."""

import pytest
from sqlalchemy import create_engine, func
from sqlalchemy.orm import sessionmaker

from models.scraper import Article, Celebrity, Mention, NewsSite, ScrapingRun
from utils.database import Base
from utils.scraper import compute_url_hash


@pytest.fixture()
def db_session():
    """Provide a fresh in-memory SQLite session for each test."""
    engine = create_engine("sqlite:///:memory:", connect_args={"check_same_thread": False})
    Base.metadata.create_all(engine)
    Session = sessionmaker(bind=engine)
    session = Session()
    yield session
    session.close()
    Base.metadata.drop_all(engine)


def _insert_article(session, site_id: int, url: str, title: str = "Test") -> Article | None:
    """Insert article if not already present. Returns None on duplicate."""
    url_hash = compute_url_hash(url)
    if session.query(Article).filter(Article.url_hash == url_hash).first():
        return None
    article = Article(site_id=site_id, title=title, url=url, url_hash=url_hash, content="test content")
    session.add(article)
    session.flush()
    return article


def _insert_mention(session, article_id: int, celebrity_id: int) -> bool:
    """Insert mention, return False if duplicate."""
    from sqlalchemy.exc import IntegrityError
    mention = Mention(article_id=article_id, celebrity_id=celebrity_id)
    session.add(mention)
    try:
        session.flush()
        return True
    except IntegrityError:
        session.rollback()
        return False


# ── Tests ──────────────────────────────────────────────────────────────────────

def test_same_article_url_not_inserted_twice(db_session):
    site = NewsSite(name="Test", url="https://test.com")
    db_session.add(site)
    db_session.flush()

    url = "https://test.com/article/1"
    a1 = _insert_article(db_session, site.id, url)
    a2 = _insert_article(db_session, site.id, url)

    assert a1 is not None
    assert a2 is None
    count = db_session.query(Article).filter(Article.url == url).count()
    assert count == 1


def test_celebrity_score_unchanged_after_duplicate_scrape(db_session):
    """Simulates running the scraper twice on the same article and verifies score stays at 1."""
    site = NewsSite(name="TestSite", url="https://testnews.com")
    db_session.add(site)
    db_session.flush()

    celeb = Celebrity(name="taylor swift", display_name="Taylor Swift", category="Music")
    db_session.add(celeb)
    db_session.flush()

    url = "https://testnews.com/article/taylor"

    # First scrape run
    article = _insert_article(db_session, site.id, url)
    assert article is not None
    _insert_mention(db_session, article.id, celeb.id)
    db_session.commit()

    score_after_run1 = db_session.query(func.count(Mention.id)).filter(
        Mention.celebrity_id == celeb.id
    ).scalar()
    assert score_after_run1 == 1

    # Second scrape run — same URL, same article
    article2 = _insert_article(db_session, site.id, url)
    assert article2 is None  # dedup: not inserted

    # Even if somehow article.id is reused, mention dedup protects score
    _insert_mention(db_session, article.id, celeb.id)
    db_session.commit()

    score_after_run2 = db_session.query(func.count(Mention.id)).filter(
        Mention.celebrity_id == celeb.id
    ).scalar()
    assert score_after_run2 == 1  # must not change


def test_mention_unique_constraint_blocks_double_count(db_session):
    site = NewsSite(name="S", url="https://s.com")
    db_session.add(site)
    db_session.flush()

    celeb = Celebrity(name="john doe", display_name="John Doe", category="Film")
    db_session.add(celeb)
    db_session.flush()

    article = _insert_article(db_session, site.id, "https://s.com/art/1")
    assert article is not None

    r1 = _insert_mention(db_session, article.id, celeb.id)
    db_session.commit()  # commit so rollback on duplicate doesn't undo r1
    r2 = _insert_mention(db_session, article.id, celeb.id)  # duplicate

    assert r1 is True
    assert r2 is False

    count = db_session.query(func.count(Mention.id)).filter(Mention.celebrity_id == celeb.id).scalar()
    assert count == 1


def test_different_articles_same_celebrity_adds_score(db_session):
    site = NewsSite(name="S", url="https://s.com")
    db_session.add(site)
    db_session.flush()

    celeb = Celebrity(name="elon musk", display_name="Elon Musk", category="Other")
    db_session.add(celeb)
    db_session.flush()

    for i in range(3):
        art = _insert_article(db_session, site.id, f"https://s.com/art/{i}")
        _insert_mention(db_session, art.id, celeb.id)
    db_session.commit()

    score = db_session.query(func.count(Mention.id)).filter(Mention.celebrity_id == celeb.id).scalar()
    assert score == 3
