# CelebTracker

A full-stack application that scrapes Indian celebrity news sites, extracts celebrity mentions using a local LLM (Ollama Gemma4), and displays a real-time popularity leaderboard.

**Tech Stack:** FastAPI · React 19 · SQLAlchemy · SQLite (WAL) · Ollama Gemma4 · Vite

---

## Architecture

```
┌──────────────┐     ┌──────────────┐     ┌──────────────┐
│   React UI   │────▶│   FastAPI    │────▶│  Ollama LLM  │
│  (Vite dev)  │     │  (uvicorn)   │     │  (gemma4)    │
│  :5173       │     │  :8000       │     │  :11434      │
└──────────────┘     └──────┬───────┘     └──────────────┘
                            │
                     ┌──────▼───────┐
                     │   SQLite DB  │
                     │  (WAL mode)  │
                     └──────────────┘
```

## Project Structure

```
├── main.py                    # FastAPI app, lifespan, router registration
├── pyproject.toml             # Dependencies (managed with uv)
├── models/
│   ├── user.py                # User model (auth)
│   └── scraper.py             # NewsSite, Article, Celebrity, Mention, ScrapingRun
├── routes/
│   ├── auth.py                # JWT auth (register, login, me)
│   ├── sites.py               # News site CRUD
│   ├── scraper.py             # Scraper pipeline trigger & monitoring
│   ├── celebrities.py         # Celebrity leaderboard queries
│   └── benchmark.py           # LLM accuracy benchmark & leaderboard comparison
├── schemas/
│   ├── user.py                # Auth request/response schemas
│   └── scraper.py             # Scraper, benchmark, leaderboard schemas
├── utils/
│   ├── auth.py                # JWT + bcrypt helpers
│   ├── database.py            # SQLAlchemy engine, session, migrations
│   ├── scraper.py             # Article fetching, link extraction, content parsing
│   └── llm.py                 # Ollama integration, prompt, response parsing
├── benchmarks/
│   ├── llm_benchmark.py       # CLI benchmark runner
│   ├── dedup_benchmark.py     # Deduplication verification
│   ├── fixtures/              # Ground truth articles (articles.json, leaderboard_articles.json)
│   └── results/               # Benchmark run outputs (JSON)
├── frontend/
│   ├── src/
│   │   ├── App.jsx            # Tab-based dashboard (Leaderboard, Scraper, Sites, Benchmark)
│   │   ├── api.js             # useFetch hook, post helper
│   │   └── components/
│   │       ├── Leaderboard.jsx
│   │       ├── LeaderboardCompare.jsx
│   │       ├── ScraperControl.jsx
│   │       ├── SiteManager.jsx
│   │       └── BenchmarkTab.jsx
│   └── vite.config.js         # Dev proxy → localhost:8000
└── tests/                     # pytest suite
```

## Getting Started

### Prerequisites

- Python 3.13+
- Node.js 18+ with pnpm
- [Ollama](https://ollama.com/) with the `gemma4` model

### 1. Backend

```bash
# Install dependencies (using uv)
uv sync

# Pull the LLM model
ollama pull gemma4

# Start Ollama (in a separate terminal)
ollama serve

# Start the API server
uv run uvicorn main:app --reload
# → http://127.0.0.1:8000
# → Swagger docs at http://127.0.0.1:8000/docs
```

### 2. Frontend

```bash
cd frontend
pnpm install
pnpm dev
# → http://localhost:5173 (proxies API calls to :8000)
```

### 3. Production Build

```bash
cd frontend && pnpm build
# FastAPI auto-serves frontend/dist/ at /
```

---

## API Endpoints

### Auth — `/auth`

| Method | Path | Description |
|--------|------|-------------|
| POST | `/auth/register` | Register a new user |
| POST | `/auth/login` | Login → JWT access token |
| GET | `/auth/me` | Current user profile (requires token) |

### Sites — `/sites`

| Method | Path | Description |
|--------|------|-------------|
| POST | `/sites` | Add a news site |
| GET | `/sites` | List all sites |
| GET | `/sites/{id}` | Get site details |
| PATCH | `/sites/{id}` | Update site (name, url, is_active, content_selector) |
| DELETE | `/sites/{id}` | Remove a site |

### Scraper — `/scraper`

| Method | Path | Description |
|--------|------|-------------|
| POST | `/scraper/run` | Trigger scraping run (202, background thread) |
| GET | `/scraper/runs` | List recent runs (limit 20) |

### Celebrities — `/celebrities`

| Method | Path | Description |
|--------|------|-------------|
| GET | `/celebrities` | Leaderboard sorted by mention count; filter by `?category=` |
| GET | `/celebrities/{id}/articles` | Articles mentioning a celebrity |

### Benchmark — `/benchmark`

| Method | Path | Description |
|--------|------|-------------|
| POST | `/benchmark/run` | Run LLM accuracy benchmark (202) |
| GET | `/benchmark/run/status` | Benchmark job status |
| GET | `/benchmark/latest` | Latest benchmark result |
| GET | `/benchmark/history` | All historical benchmark runs |
| GET | `/benchmark/articles` | List benchmark fixture articles |
| POST | `/benchmark/articles` | Add a benchmark article |
| DELETE | `/benchmark/articles/{idx}` | Remove a benchmark article |
| GET | `/benchmark/leaderboard-fixture` | Get leaderboard comparison fixture |
| GET | `/benchmark/leaderboard-fixture/sample` | Download sample template |
| POST | `/benchmark/leaderboard-fixture/upload` | Upload comparison fixture |
| POST | `/benchmark/leaderboard-compare/run` | Run manual vs LLM comparison (202) |
| GET | `/benchmark/leaderboard-compare/status` | Comparison job status |

---

## Scraper Pipeline

```
Active Sites → Fetch HTML → Extract Article Links → Fetch Articles → LLM Extraction → Store
```

**Multi-layer content extraction:**
1. Per-site CSS selector override (configurable in UI)
2. Trafilatura (automatic content extraction)
3. Heuristic CSS fallbacks (`article`, `main`, `[itemprop='articleBody']`)

**Deduplication:** SHA-256 of URL prevents duplicate articles. `UNIQUE(article_id, celebrity_id)` prevents duplicate mentions.

**Pre-configured sites:** Pinkvilla, Bollywood Hungama, MissMalini, Koimoi, Filmfare, The Hindu (Entertainment)

## LLM Extraction

Uses Ollama Gemma4 locally with a structured prompt:
- Extracts only genuine celebrities (actors, athletes, politicians, etc.)
- Strips "ALSO READ" / related article sections before extraction
- Excludes bodyguards, assistants, children, fans, non-public figures
- Smart truncation at sentence boundaries (max 6000 chars)
- In-process caching to avoid repeat LLM calls
- Categories: `Sports`, `Music`, `Film`, `Politics`, `TV`, `Other`

## Benchmark System

Measures LLM extraction accuracy against hand-labelled ground truth.

```bash
# CLI
python -m benchmarks.llm_benchmark --verbose

# Or via the UI Benchmark tab
```

**Metrics:** Precision, Recall, F1 (overall + per-category), latency (avg/p95), per-article TP/FP/FN breakdown with predicted vs expected name comparison.

---

## Environment Variables

| Variable | Default | Description |
|----------|---------|-------------|
| `OLLAMA_BASE_URL` | `http://localhost:11434` | Ollama server URL |
| `OLLAMA_MODEL` | `gemma4` | LLM model name |
| `OLLAMA_TIMEOUT` | `180` | LLM request timeout (seconds) |
| `OLLAMA_NUM_CTX` | `8192` | LLM context window size |
| `LLM_CACHE_ENABLED` | `true` | In-process LLM cache |
| `SCRAPE_DELAY_SECONDS` | `1.0` | Delay between scrape requests |
| `MAX_ARTICLES_PER_SITE` | `20` | Max articles fetched per site |
| `REQUEST_TIMEOUT_SECONDS` | `15` | HTTP request timeout |
| `MAX_CONTENT_CHARS` | `4000` | Max stored article content length |
| `SCRAPER_MAX_WORKERS` | `5` | Concurrent scraper threads |
| `SCRAPER_MAX_RETRIES` | `3` | Retry count per failed request |

## Database

SQLite with WAL mode for concurrent read/write. Auto-creates tables on startup. Auto-migrates schema changes (e.g., adding `content_selector` column).

## Testing

```bash
pytest
```

Tests cover auth, scraping, LLM parsing, deduplication, benchmark jobs, and end-to-end workflows.