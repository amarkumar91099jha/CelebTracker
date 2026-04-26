"""Celebrity leaderboard and detail routes."""

from typing import Optional

from fastapi import APIRouter, Depends
from sqlalchemy import func
from sqlalchemy.orm import Session

from models.scraper import Article, Celebrity, Mention
from schemas.scraper import ArticleResponse, CelebrityResponse
from utils.database import get_db

router = APIRouter(prefix="/celebrities", tags=["celebrities"])


@router.get("", response_model=list[CelebrityResponse])
def list_celebrities(
    category: Optional[str] = None,
    limit: int = 50,
    db: Session = Depends(get_db),
):
    """Return celebrities ordered by mention count (popularity score)."""
    q = (
        db.query(
            Celebrity,
            func.count(Mention.id).label("score"),
        )
        .outerjoin(Mention, Mention.celebrity_id == Celebrity.id)
        .group_by(Celebrity.id)
    )
    if category:
        q = q.filter(Celebrity.category == category)

    rows = q.order_by(func.count(Mention.id).desc()).limit(limit).all()

    result = []
    for celeb, score in rows:
        result.append(
            CelebrityResponse(
                id=celeb.id,
                name=celeb.name,
                display_name=celeb.display_name,
                category=celeb.category,
                score=score,
                created_at=celeb.created_at,
            )
        )
    return result


@router.get("/{celebrity_id}/articles", response_model=list[ArticleResponse])
def celebrity_articles(
    celebrity_id: int,
    limit: int = 20,
    db: Session = Depends(get_db),
):
    """Return articles that mention a specific celebrity."""
    articles = (
        db.query(Article)
        .join(Mention, Mention.article_id == Article.id)
        .filter(Mention.celebrity_id == celebrity_id)
        .order_by(Article.scraped_at.desc())
        .limit(limit)
        .all()
    )
    return articles
