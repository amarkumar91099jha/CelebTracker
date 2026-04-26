"""Routes for triggering and monitoring scraper runs."""

import logging
import threading
from datetime import datetime

from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session
from models.scraper import Article, Celebrity, Mention, NewsSite, ScrapingRun
from schemas.scraper import ScrapingRunResponse
from utils.database import SessionLocal, get_db
from utils.llm import extract_celebrities
from utils.scraper import fetch_site_articles

logger = logging.getLogger(__name__)
router = APIRouter(prefix="/scraper", tags=["scraper"])


def _run_pipeline(run_id: int) -> None:
    """Full scrape-extract-store pipeline executed in a background thread."""
    db: Session = SessionLocal()
    run = db.query(ScrapingRun).filter(ScrapingRun.id == run_id).first()
    if not run:
        db.close()
        return

    try:
        active_sites = db.query(NewsSite).filter(NewsSite.is_active.is_(True)).all()
        total_found = 0
        total_new = 0

        for site in active_sites:
            raw_articles = fetch_site_articles(site.url, content_selector=site.content_selector)
            total_found += len(raw_articles)

            for raw in raw_articles:
                # ── Deduplication gate ─────────────────────────────────────
                existing = (
                    db.query(Article)
                    .filter(Article.url_hash == raw["url_hash"])
                    .first()
                )
                if existing:
                    continue

                # ── Persist article ────────────────────────────────────────
                article = Article(
                    site_id=site.id,
                    title=raw.get("title"),
                    url=raw["url"],
                    url_hash=raw["url_hash"],
                    content=raw.get("content"),
                )
                try:
                    with db.begin_nested():
                        db.add(article)
                        db.flush()  # get article.id; savepoint rolled back on duplicate
                except IntegrityError:
                    continue  # race condition: another thread inserted it first
                total_new += 1

                # ── LLM extraction ─────────────────────────────────────────
                llm_text = f"{raw.get('title', '')}\n\n{raw.get('content', '')}".strip()
                celebrities = extract_celebrities(llm_text)
                for entry in celebrities:
                    normalised = entry["name"].lower().strip()
                    celebrity = (
                        db.query(Celebrity)
                        .filter(Celebrity.name == normalised)
                        .first()
                    )
                    if not celebrity:
                        try:
                            with db.begin_nested():
                                celebrity = Celebrity(
                                    name=normalised,
                                    display_name=entry["name"].strip(),
                                    category=entry["category"],
                                )
                                db.add(celebrity)
                                db.flush()
                        except IntegrityError:
                            celebrity = (
                                db.query(Celebrity)
                                .filter(Celebrity.name == normalised)
                                .first()
                            )

                    if celebrity:
                        try:
                            with db.begin_nested():
                                db.add(Mention(article_id=article.id, celebrity_id=celebrity.id))
                                db.flush()
                        except IntegrityError:
                            pass  # UNIQUE(article_id, celebrity_id) — already counted

            db.commit()

        run.articles_found = total_found
        run.new_articles = total_new
        run.status = "done"
        run.finished_at = datetime.utcnow()
        db.commit()
        logger.info("Scraping run %d complete: %d found, %d new.", run_id, total_found, total_new)

    except Exception as exc:  # noqa: BLE001
        logger.exception("Scraping run %d failed: %s", run_id, exc)
        db.rollback()
        run.status = "failed"
        run.error_message = str(exc)
        run.finished_at = datetime.utcnow()
        db.commit()
    finally:
        db.close()


@router.post("/run", response_model=ScrapingRunResponse, status_code=202)
def trigger_run(db: Session = Depends(get_db)):
    """Trigger a new scraping run. Returns immediately; pipeline runs in background."""
    # Prevent multiple simultaneous runs
    active = (
        db.query(ScrapingRun).filter(ScrapingRun.status == "running").first()
    )
    if active:
        raise HTTPException(
            status_code=409, detail=f"A scraping run (id={active.id}) is already in progress."
        )

    run = ScrapingRun()
    db.add(run)
    db.commit()
    db.refresh(run)

    thread = threading.Thread(target=_run_pipeline, args=(run.id,), daemon=True)
    thread.start()

    return run


@router.get("/runs", response_model=list[ScrapingRunResponse])
def list_runs(limit: int = 20, db: Session = Depends(get_db)):
    return (
        db.query(ScrapingRun)
        .order_by(ScrapingRun.started_at.desc())
        .limit(limit)
        .all()
    )


@router.get("/runs/{run_id}", response_model=ScrapingRunResponse)
def get_run(run_id: int, db: Session = Depends(get_db)):
    run = db.query(ScrapingRun).filter(ScrapingRun.id == run_id).first()
    if not run:
        raise HTTPException(status_code=404, detail="Run not found.")
    return run
