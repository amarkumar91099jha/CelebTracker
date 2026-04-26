"""Benchmark results API — exposes the latest LLM benchmark run."""

import difflib
import json
import logging
import threading
from datetime import datetime
from pathlib import Path

from fastapi import APIRouter, HTTPException, UploadFile, File
from fastapi.responses import FileResponse

from schemas.scraper import BenchmarkResult, BenchmarkRunJob, BenchmarkArticleEntry, LeaderboardCompareJob, LeaderboardCompareResult, LeaderboardEntry

logger = logging.getLogger(__name__)
router = APIRouter(prefix="/benchmark", tags=["benchmark"])

RESULTS_DIR = Path(__file__).resolve().parent.parent / "benchmarks" / "results"
ARTICLES_PATH = Path(__file__).resolve().parent.parent / "benchmarks" / "fixtures" / "articles.json"
FIXTURE_PATH = Path(__file__).resolve().parent.parent / "benchmarks" / "fixtures" / "leaderboard_articles.json"
SAMPLE_TEMPLATE_PATH = Path(__file__).resolve().parent.parent / "benchmarks" / "fixtures" / "leaderboard_sample_template.json"
REQUEST_TIMEOUT = 15.0

# ── Leaderboard comparison job ────────────────────────────────────────────────

_compare_lock = threading.Lock()
_compare_job: dict = {
    "status": "idle",
    "started_at": None,
    "finished_at": None,
    "result": None,
    "error": None,
}

# ── LLM benchmark run job ─────────────────────────────────────────────────────

_benchmark_lock = threading.Lock()
_benchmark_job: dict = {
    "status": "idle",
    "started_at": None,
    "finished_at": None,
    "result": None,
    "error": None,
}


def _fuzzy_canonicalise(keys: set[str]) -> dict[str, str]:
    """Map each name key to a canonical key using fuzzy matching.

    Two keys are merged when ``difflib.SequenceMatcher`` similarity >= 0.85
    AND they share at least one token (word).  The alphabetically-first key
    from each group becomes the canonical representative.
    Returns a dict: raw_key → canonical_key.
    """
    sorted_keys = sorted(keys)
    canonical_map: dict[str, str] = {}

    for key in sorted_keys:
        key_tokens = set(key.split())
        best_match = None
        for canon in list(canonical_map.values()):
            # Only check each canonical key once
            if canon in canonical_map.values():
                ratio = difflib.SequenceMatcher(None, key, canon).ratio()
                canon_tokens = set(canon.split())
                if ratio >= 0.85 and key_tokens & canon_tokens:
                    best_match = canon
                    break
        canonical_map[key] = best_match if best_match else key

    return canonical_map


def _run_compare_pipeline() -> None:
    """Fetch each fixture article, run LLM, build both leaderboards."""
    try:
        import httpx
        from utils.scraper import _extract_article_content, _HEADERS
        from utils.llm import extract_celebrities

        fixture = json.loads(FIXTURE_PATH.read_text())
        # Strip entries that only have _note
        articles = [a for a in fixture if "url" in a or "text" in a]

        # Build manual leaderboard from fixture annotations
        manual_counts: dict[str, dict] = {}
        for article in articles:
            for celeb in article.get("manual_celebrities", []):
                key = celeb["name"].lower().strip()
                if key not in manual_counts:
                    manual_counts[key] = {
                        "display_name": celeb["name"].strip(),
                        "category": celeb.get("category", "Other"),
                        "score": 0,
                    }
                manual_counts[key]["score"] += 1

        # Fetch each article and run LLM.
        # If the fixture entry has a "text" field, use it directly (no HTTP).
        scraper_counts: dict[str, dict] = {}
        articles_processed = 0

        for article in articles:
            url = article.get("url", "(inline)")
            inline_text = article.get("text", "").strip()
            try:
                if inline_text:
                    content = inline_text
                else:
                    with httpx.Client(
                        headers=_HEADERS,
                        timeout=REQUEST_TIMEOUT,
                        follow_redirects=True,
                        verify=False,
                    ) as client:
                        resp = client.get(url)
                        resp.raise_for_status()
                        fetched_title, fetched_body = _extract_article_content(resp.text)
                        content = f"{fetched_title}\n\n{fetched_body}".strip()

                # Run LLM extraction on the article content
                celebrities = extract_celebrities(content)
                for entry in celebrities:
                    key = entry["name"].lower().strip()
                    if key not in scraper_counts:
                        scraper_counts[key] = {
                            "display_name": entry["name"].strip(),
                            "category": entry.get("category", "Other"),
                            "score": 0,
                        }
                    scraper_counts[key]["score"] += 1

                articles_processed += 1
            except Exception as exc:
                logger.warning("Leaderboard compare: failed to process %s: %s", url, exc)

        # Apply fuzzy canonicalisation so "Taylor Swift" and "Swift" merge
        all_raw_keys = set(manual_counts) | set(scraper_counts)
        canon_map = _fuzzy_canonicalise(all_raw_keys)

        def _merge_counts(raw: dict[str, dict]) -> dict[str, dict]:
            merged: dict[str, dict] = {}
            for key, data in raw.items():
                canon = canon_map[key]
                if canon not in merged:
                    merged[canon] = dict(data)
                else:
                    merged[canon]["score"] += data["score"]
            return merged

        manual_counts = _merge_counts(manual_counts)
        scraper_counts = _merge_counts(scraper_counts)

        manual_lb = sorted(manual_counts.values(), key=lambda x: -x["score"])
        scraper_lb = sorted(scraper_counts.values(), key=lambda x: -x["score"])

        # Build merged score comparison — all celebrities from either side
        all_keys = set(manual_counts) | set(scraper_counts)
        score_comparison = []
        for key in all_keys:
            m = manual_counts.get(key)
            s = scraper_counts.get(key)
            manual_score = m["score"] if m else 0
            scraper_score = s["score"] if s else 0
            display_name = (m or s)["display_name"]
            category = (m or s)["category"]
            if manual_score > 0 and scraper_score > 0:
                status = "match"
            elif manual_score == 0:
                status = "false_positive"
            else:
                status = "false_negative"
            score_comparison.append({
                "display_name": display_name,
                "category": category,
                "manual_score": manual_score,
                "scraper_score": scraper_score,
                "status": status,
            })
        # Sort: matches first, then false negatives, then false positives; within each group by manual score desc
        _order = {"match": 0, "false_negative": 1, "false_positive": 2}
        score_comparison.sort(key=lambda x: (_order[x["status"]], -x["manual_score"]))

        with _compare_lock:
            _compare_job.update(
                {
                    "status": "done",
                    "finished_at": datetime.utcnow().isoformat(),
                    "result": {
                        "manual_leaderboard": manual_lb,
                        "scraper_leaderboard": scraper_lb,
                        "score_comparison": score_comparison,
                        "articles_total": len(articles),
                        "articles_processed": articles_processed,
                    },
                    "error": None,
                }
            )
        logger.info(
            "Leaderboard compare done: %d/%d articles, %d manual celebrities, %d scraper celebrities.",
            articles_processed,
            len(articles),
            len(manual_lb),
            len(scraper_lb),
        )

    except Exception as exc:
        logger.exception("Leaderboard compare pipeline failed: %s", exc)
        with _compare_lock:
            _compare_job.update(
                {
                    "status": "failed",
                    "finished_at": datetime.utcnow().isoformat(),
                    "error": str(exc),
                }
            )


@router.get("/latest", response_model=BenchmarkResult)
def get_latest_benchmark():
    """Return the most recent benchmark result file."""
    if not RESULTS_DIR.exists():
        raise HTTPException(status_code=404, detail="No benchmark results found. Run the benchmark first.")

    files = sorted(RESULTS_DIR.glob("run_*.json"), reverse=True)
    if not files:
        raise HTTPException(status_code=404, detail="No benchmark results found. Run the benchmark first.")

    with open(files[0]) as f:
        data = json.load(f)

    return BenchmarkResult(**data)


@router.get("/history")
def benchmark_history():
    """Return a list of all benchmark run timestamps and their overall F1."""
    if not RESULTS_DIR.exists():
        return []

    history = []
    for path in sorted(RESULTS_DIR.glob("run_*.json"), reverse=True):
        try:
            with open(path) as f:
                data = json.load(f)
            history.append(
                {
                    "run_at": data.get("run_at"),
                    "overall_f1": data.get("overall_f1"),
                    "overall_precision": data.get("overall_precision"),
                    "overall_recall": data.get("overall_recall"),
                    "total_articles": data.get("total_articles"),
                }
            )
        except (json.JSONDecodeError, KeyError):
            continue

    return history


# ── Leaderboard Comparison ────────────────────────────────────────────────────

@router.get("/leaderboard-fixture")
def get_leaderboard_fixture():
    """Return the current fixture file so the UI can display which articles are configured."""
    if not FIXTURE_PATH.exists():
        return []
    fixture = json.loads(FIXTURE_PATH.read_text())
    return [a for a in fixture if "url" in a or "text" in a]


@router.get("/leaderboard-fixture/sample")
def download_sample_template():
    """Return the sample template JSON so users know the expected format."""
    from fastapi.responses import FileResponse
    if not SAMPLE_TEMPLATE_PATH.exists():
        raise HTTPException(status_code=404, detail="Sample template not found.")
    return FileResponse(
        path=str(SAMPLE_TEMPLATE_PATH),
        media_type="application/json",
        filename="leaderboard_sample_template.json",
    )


@router.post("/leaderboard-fixture/upload", status_code=200)
async def upload_leaderboard_fixture(file: UploadFile = File(...)):
    """Replace the fixture file with an uploaded JSON file.

    Expected format: a JSON array of objects, each with:
      - "url": string (label / live URL)
      - "text": string (optional inline article text — skips HTTP fetch)
      - "manual_celebrities": array of {name, category}
    """
    if not file.filename or not file.filename.endswith(".json"):
        raise HTTPException(status_code=400, detail="Only .json files are accepted.")

    raw = await file.read()
    if len(raw) > 512 * 1024:  # 512 KB safety cap
        raise HTTPException(status_code=413, detail="File too large (max 512 KB).")

    try:
        data = json.loads(raw)
    except json.JSONDecodeError as exc:
        raise HTTPException(status_code=400, detail=f"Invalid JSON: {exc}") from exc

    if not isinstance(data, list):
        raise HTTPException(status_code=400, detail="JSON must be an array of article objects.")

    # Basic schema validation
    for i, entry in enumerate(data):
        if not isinstance(entry, dict):
            raise HTTPException(status_code=400, detail=f"Entry {i} is not an object.")
        if "url" not in entry and "text" not in entry:
            raise HTTPException(
                status_code=400,
                detail=f"Entry {i} must have at least a 'url' or 'text' field.",
            )
        for celeb in entry.get("manual_celebrities", []):
            if not isinstance(celeb, dict) or "name" not in celeb:
                raise HTTPException(
                    status_code=400,
                    detail=f"Entry {i}: each manual_celebrities item must have a 'name' field.",
                )

    FIXTURE_PATH.parent.mkdir(parents=True, exist_ok=True)
    FIXTURE_PATH.write_text(json.dumps(data, indent=2, ensure_ascii=False))
    logger.info("Leaderboard fixture updated via upload: %d articles.", len(data))
    return {"articles": len(data), "message": "Fixture updated successfully."}


@router.post("/leaderboard-compare/run", status_code=202)
def start_leaderboard_compare():
    """Trigger a leaderboard comparison run in the background. Returns immediately."""
    with _compare_lock:
        if _compare_job["status"] == "running":
            raise HTTPException(status_code=409, detail="A comparison is already running.")
        if not FIXTURE_PATH.exists():
            raise HTTPException(status_code=404, detail="Fixture file not found. Upload a fixture first.")
        _compare_job.update(
            {
                "status": "running",
                "started_at": datetime.utcnow().isoformat(),
                "finished_at": None,
                "result": None,
                "error": None,
            }
        )
    threading.Thread(target=_run_compare_pipeline, daemon=True).start()
    return {"status": "running"}


@router.get("/leaderboard-compare/status", response_model=LeaderboardCompareJob)
def get_leaderboard_compare_status():
    """Return the current state (and result when done) of the comparison job."""
    with _compare_lock:
        return dict(_compare_job)


# ── LLM benchmark run ─────────────────────────────────────────────────────────

def _run_benchmark_pipeline() -> None:
    """Run the full LLM accuracy benchmark and write results to disk."""
    try:
        import sys
        from pathlib import Path as _Path
        sys.path.insert(0, str(_Path(__file__).resolve().parent.parent))
        from benchmarks.llm_benchmark import run_benchmark

        result = run_benchmark(verbose=False)
        with _benchmark_lock:
            _benchmark_job.update(
                {
                    "status": "done",
                    "finished_at": datetime.utcnow().isoformat(),
                    "result": result,
                    "error": None,
                }
            )
    except Exception as exc:
        logger.exception("Benchmark pipeline failed: %s", exc)
        with _benchmark_lock:
            _benchmark_job.update(
                {
                    "status": "failed",
                    "finished_at": datetime.utcnow().isoformat(),
                    "error": str(exc),
                }
            )


@router.post("/run", status_code=202)
def start_benchmark_run():
    """Trigger the LLM accuracy benchmark in the background. Returns 202 immediately."""
    with _benchmark_lock:
        if _benchmark_job["status"] == "running":
            raise HTTPException(status_code=409, detail="A benchmark run is already in progress.")
        fixtures_path = Path(__file__).resolve().parent.parent / "benchmarks" / "fixtures" / "articles.json"
        if not fixtures_path.exists():
            raise HTTPException(
                status_code=404,
                detail="Benchmark fixture not found at benchmarks/fixtures/articles.json.",
            )
        _benchmark_job.update(
            {
                "status": "running",
                "started_at": datetime.utcnow().isoformat(),
                "finished_at": None,
                "result": None,
                "error": None,
            }
        )
    threading.Thread(target=_run_benchmark_pipeline, daemon=True).start()
    return {"status": "running"}


@router.get("/run/status", response_model=BenchmarkRunJob)
def get_benchmark_run_status():
    """Return the current state of the LLM benchmark job."""
    with _benchmark_lock:
        return dict(_benchmark_job)


# ── Benchmark article management ──────────────────────────────────────────────

@router.get("/articles")
def get_benchmark_articles():
    """Return all articles in the LLM accuracy benchmark fixture."""
    if not ARTICLES_PATH.exists():
        return []
    return json.loads(ARTICLES_PATH.read_text())


@router.post("/articles", status_code=201)
def add_benchmark_article(entry: BenchmarkArticleEntry):
    """Append a new article URL to the LLM benchmark fixture."""
    articles = json.loads(ARTICLES_PATH.read_text()) if ARTICLES_PATH.exists() else []
    existing_urls = {a.get("url", "") for a in articles}
    if entry.url in existing_urls:
        raise HTTPException(status_code=409, detail="URL already exists in the benchmark fixture.")
    new_entry: dict = {
        "url": entry.url,
        "expected": [
            {"name": e.name.strip("\"' \t"), "category": e.category}
            for e in entry.expected
        ],
    }
    articles.append(new_entry)
    ARTICLES_PATH.parent.mkdir(parents=True, exist_ok=True)
    ARTICLES_PATH.write_text(json.dumps(articles, indent=2, ensure_ascii=False))
    logger.info("Benchmark article added: %s", entry.url)
    return {"index": len(articles) - 1, "message": "Article added."}


@router.delete("/articles/{idx}", status_code=200)
def delete_benchmark_article(idx: int):
    """Remove an article by its 0-based index from the benchmark fixture."""
    if not ARTICLES_PATH.exists():
        raise HTTPException(status_code=404, detail="No benchmark articles fixture found.")
    articles = json.loads(ARTICLES_PATH.read_text())
    if idx < 0 or idx >= len(articles):
        raise HTTPException(status_code=404, detail=f"Index {idx} out of range (fixture has {len(articles)} articles).")
    removed = articles.pop(idx)
    ARTICLES_PATH.write_text(json.dumps(articles, indent=2, ensure_ascii=False))
    logger.info("Benchmark article removed: %s", removed.get("url", "(inline)"))
    return {"removed": removed.get("url", "(inline)"), "remaining": len(articles)}

