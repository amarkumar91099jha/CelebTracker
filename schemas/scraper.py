from datetime import datetime
from typing import Literal, Optional

from pydantic import BaseModel, HttpUrl

CategoryEnum = Literal["Sports", "Music", "Film", "Politics", "TV", "Other"]


# ── NewsSite ──────────────────────────────────────────────────────────────────

class NewsSiteCreate(BaseModel):
    name: str
    url: str
    is_active: bool = True
    content_selector: Optional[str] = None


class NewsSiteUpdate(BaseModel):
    name: Optional[str] = None
    url: Optional[str] = None
    is_active: Optional[bool] = None
    content_selector: Optional[str] = None


class NewsSiteResponse(BaseModel):
    id: int
    name: str
    url: str
    is_active: bool
    created_at: datetime
    content_selector: Optional[str] = None

    class Config:
        from_attributes = True


# ── Celebrity ─────────────────────────────────────────────────────────────────

class CelebrityResponse(BaseModel):
    id: int
    name: str
    display_name: str
    category: str
    score: int  # populated via SQL aggregation, not a DB column
    created_at: datetime

    class Config:
        from_attributes = True


# ── ScrapingRun ───────────────────────────────────────────────────────────────

class ScrapingRunResponse(BaseModel):
    id: int
    started_at: datetime
    finished_at: Optional[datetime] = None
    status: str
    articles_found: int
    new_articles: int
    error_message: Optional[str] = None

    class Config:
        from_attributes = True


# ── Article ───────────────────────────────────────────────────────────────────

class ArticleResponse(BaseModel):
    id: int
    title: Optional[str] = None
    url: str
    scraped_at: datetime

    class Config:
        from_attributes = True


# ── Benchmark ─────────────────────────────────────────────────────────────────

class BenchmarkExpectedCeleb(BaseModel):
    name: str
    category: str = "Other"


class BenchmarkArticleEntry(BaseModel):
    url: str
    expected: list[BenchmarkExpectedCeleb] = []


class BenchmarkCategoryResult(BaseModel):
    category: str
    precision: float
    recall: float
    f1: float
    true_positives: int
    false_positives: int
    false_negatives: int


class PredictedName(BaseModel):
    name: str
    category: str = "Other"


class BenchmarkArticleResult(BaseModel):
    url: str
    true_positives: int
    false_positives: int
    false_negatives: int
    precision: Optional[float]
    recall: Optional[float]
    f1: Optional[float]
    latency_ms: Optional[int] = None
    skipped: bool = False
    skip_reason: Optional[str] = None
    predicted_names: Optional[list[PredictedName]] = None
    expected_names: Optional[list[PredictedName]] = None


class BenchmarkResult(BaseModel):
    run_at: str
    overall_precision: float
    overall_recall: float
    overall_f1: float
    total_articles: int
    avg_latency_ms: Optional[int] = None
    p95_latency_ms: Optional[int] = None
    categories: list[BenchmarkCategoryResult]
    per_article: Optional[list[BenchmarkArticleResult]] = None


class BenchmarkRunJob(BaseModel):
    status: str  # idle | running | done | failed
    started_at: Optional[str] = None
    finished_at: Optional[str] = None
    result: Optional[BenchmarkResult] = None
    error: Optional[str] = None


# ── Leaderboard Comparison ────────────────────────────────────────────────────

class LeaderboardEntry(BaseModel):
    display_name: str
    category: str
    score: int  # number of articles in the fixed set where this celebrity appears


class ScoreComparison(BaseModel):
    display_name: str
    category: str
    manual_score: int   # 0 = not in manual annotations (false positive)
    scraper_score: int  # 0 = not detected by LLM (false negative)
    status: str         # "match" | "false_positive" | "false_negative"


class LeaderboardCompareResult(BaseModel):
    manual_leaderboard: list[LeaderboardEntry]
    scraper_leaderboard: list[LeaderboardEntry]
    score_comparison: list[ScoreComparison]
    articles_total: int
    articles_processed: int


class LeaderboardCompareJob(BaseModel):
    status: str  # idle | running | done | failed
    started_at: Optional[str] = None
    finished_at: Optional[str] = None
    result: Optional[LeaderboardCompareResult] = None
    error: Optional[str] = None
