from datetime import datetime

from sqlalchemy import (
    Boolean,
    Column,
    DateTime,
    ForeignKey,
    Integer,
    String,
    Text,
    UniqueConstraint,
)
from sqlalchemy.orm import relationship

from utils.database import Base


class NewsSite(Base):
    __tablename__ = "news_sites"

    id = Column(Integer, primary_key=True, index=True)
    name = Column(String, nullable=False)
    url = Column(String, unique=True, nullable=False)
    is_active = Column(Boolean, default=True, nullable=False)
    created_at = Column(DateTime, default=datetime.utcnow, nullable=False)
    # Optional CSS selector override — if set, used instead of trafilatura/auto-detect.
    # Example: ".article-content" or "div[itemprop='articleBody']"
    content_selector = Column(String, nullable=True)

    articles = relationship("Article", back_populates="site")


class Article(Base):
    __tablename__ = "articles"

    id = Column(Integer, primary_key=True, index=True)
    site_id = Column(Integer, ForeignKey("news_sites.id"), nullable=False)
    title = Column(String, nullable=True)
    url = Column(String, nullable=False)
    url_hash = Column(String(64), unique=True, nullable=False, index=True)
    content = Column(Text, nullable=True)
    scraped_at = Column(DateTime, default=datetime.utcnow, nullable=False)

    site = relationship("NewsSite", back_populates="articles")
    mentions = relationship("Mention", back_populates="article")


class Celebrity(Base):
    __tablename__ = "celebrities"

    id = Column(Integer, primary_key=True, index=True)
    name = Column(String, unique=True, nullable=False, index=True)  # normalized lowercase
    display_name = Column(String, nullable=False)
    category = Column(String, nullable=False, default="Other")  # Sports|Music|Film|Politics|TV|Other
    created_at = Column(DateTime, default=datetime.utcnow, nullable=False)

    mentions = relationship("Mention", back_populates="celebrity")


class Mention(Base):
    __tablename__ = "mentions"

    id = Column(Integer, primary_key=True, index=True)
    article_id = Column(Integer, ForeignKey("articles.id"), nullable=False)
    celebrity_id = Column(Integer, ForeignKey("celebrities.id"), nullable=False)

    __table_args__ = (
        UniqueConstraint("article_id", "celebrity_id", name="uq_mention_article_celebrity"),
    )

    article = relationship("Article", back_populates="mentions")
    celebrity = relationship("Celebrity", back_populates="mentions")


class ScrapingRun(Base):
    __tablename__ = "scraping_runs"

    id = Column(Integer, primary_key=True, index=True)
    started_at = Column(DateTime, default=datetime.utcnow, nullable=False)
    finished_at = Column(DateTime, nullable=True)
    status = Column(String, default="running", nullable=False)  # running|done|failed
    articles_found = Column(Integer, default=0, nullable=False)
    new_articles = Column(Integer, default=0, nullable=False)
    error_message = Column(Text, nullable=True)
