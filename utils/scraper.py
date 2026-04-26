"""Web scraping utilities: fetch article links and content from news sites."""

import hashlib
import logging
import os
import time
import warnings
from concurrent.futures import ThreadPoolExecutor, as_completed
from dataclasses import dataclass, field
from urllib.parse import urljoin, urlparse

import httpx
from bs4 import BeautifulSoup

# Suppress SSL verification warnings caused by corporate proxy certificates
warnings.filterwarnings("ignore", message=".*Unverified HTTPS.*")

logger = logging.getLogger(__name__)

SCRAPE_DELAY = float(os.getenv("SCRAPE_DELAY_SECONDS", "1.0"))
MAX_ARTICLES_PER_SITE = int(os.getenv("MAX_ARTICLES_PER_SITE", "20"))
REQUEST_TIMEOUT = float(os.getenv("REQUEST_TIMEOUT_SECONDS", "15"))
MAX_CONTENT_CHARS = int(os.getenv("MAX_CONTENT_CHARS", "4000"))
SCRAPER_MAX_WORKERS = int(os.getenv("SCRAPER_MAX_WORKERS", "5"))
SCRAPER_MAX_RETRIES = int(os.getenv("SCRAPER_MAX_RETRIES", "3"))

_HEADERS = {
    "User-Agent": (
        "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) "
        "AppleWebKit/537.36 (KHTML, like Gecko) "
        "Chrome/124.0.0.0 Safari/537.36"
    )
}


# ── Per-site scraping configuration ───────────────────────────────────────────

@dataclass
class _SiteConfig:
    """Scraping hints for a specific news domain.

    All fields are optional — missing values fall back to the global defaults
    used by the generic extraction logic.
    """
    # Sub-path that yields a denser article listing than the site root.
    # e.g. "/news/bollywood/" for Bollywood Hungama.
    feed_path: str = "/"
    # CSS selector that best extracts the article body for this site.
    # Used as the built-in layer-1 selector (DB content_selector overrides it).
    content_selector: str | None = None
    # Minimum number of "/" characters in the URL path to qualify as an article.
    link_min_depth: int = 2
    # If non-empty, a link must contain at least one of these substrings.
    link_must_contain: list[str] = field(default_factory=list)
    # Extra substrings that disqualify a link (appended to global skip list).
    link_skip_extra: list[str] = field(default_factory=list)


# Keyed by netloc (e.g. "www.pinkvilla.com").
# Sites not listed here get fully generic behaviour.
SITE_CONFIGS: dict[str, _SiteConfig] = {
    # ── PinkVilla ──────────────────────────────────────────────────────────────
    # Articles: /entertainment/<section>/<title>-<id>
    "www.pinkvilla.com": _SiteConfig(
        feed_path="/",
        content_selector=".article-body",
        link_min_depth=3,
    ),
    # ── Bollywood Hungama ──────────────────────────────────────────────────────
    # Articles: /news/bollywood/<slug>  and  /movie/<slug>/critic-review/…
    "www.bollywoodhungama.com": _SiteConfig(
        feed_path="/news/bollywood/",
        content_selector="article",
        link_min_depth=3,
        link_must_contain=["/news/", "/movie/"],
        link_skip_extra=[
            "/photos/", "/videos/", "/celebrities/top-100",
            "/movies/top-100", "/movies/movie-review", "/music/top-100",
            "/box-office-collections/",
        ],
    ),
    # ── MissMalini ────────────────────────────────────────────────────────────
    # Articles live at the root: /<article-slug>  (path depth = 1)
    "www.missmalini.com": _SiteConfig(
        feed_path="/",
        content_selector=".articleWrapper",
        link_min_depth=1,
        link_skip_extra=["/category/", "/author/", "/web-stor", "/tag/"],
    ),
    # ── Koimoi ────────────────────────────────────────────────────────────────
    # Articles: /bollywood-news/<slug>  /bollywood-movies/movie-reviews/<slug>
    #           /reviews/<section>/<slug>
    "www.koimoi.com": _SiteConfig(
        feed_path="/",
        content_selector="article",
        link_min_depth=3,
        link_skip_extra=[
            "/box-office/crore-club", "/box-office/highest",
            "/box-office/all-time", "/box-office/profitable",
            "/box-office/bollywood-box-office",
            "/box-office/directors-box-office",
        ],
    ),
    # ── Filmfare ──────────────────────────────────────────────────────────────
    # Articles: /news/<section>/<title>_<id>.html
    "www.filmfare.com": _SiteConfig(
        feed_path="/news/bollywood",
        content_selector=".article-content",
        link_min_depth=3,
        link_must_contain=["/news/"],
        link_skip_extra=["/awards/", "/reviews/", "/search/"],
    ),
    # ── The Hindu (Entertainment) ─────────────────────────────────────────────
    # Articles end with /article<id>.ece
    "www.thehindu.com": _SiteConfig(
        feed_path="/entertainment/",
        content_selector="div[itemprop='articleBody']",
        link_min_depth=4,
        link_must_contain=[".ece"],
    ),
}


def compute_url_hash(url: str) -> str:
    """Return the SHA-256 hex digest of the normalised URL."""
    normalised = url.strip().rstrip("/").lower()
    return hashlib.sha256(normalised.encode()).hexdigest()


def _is_same_domain(base_url: str, link: str) -> bool:
    base_host = urlparse(base_url).netloc
    link_host = urlparse(link).netloc
    return link_host == "" or link_host == base_host


def _extract_article_links(
    feed_url: str,
    html: str,
    site_cfg: _SiteConfig | None = None,
) -> list[str]:
    """Pull unique article-like href links from a feed/homepage HTML document.

    ``site_cfg`` applies per-domain depth, must-contain, and skip filters on
    top of the global heuristics.
    """
    cfg = site_cfg or _SiteConfig()
    soup = BeautifulSoup(html, "lxml")
    seen: set[str] = set()
    links: list[str] = []

    # Global skip patterns + any site-specific extras
    _GLOBAL_SKIP = ("/tag/", "/category/", "/search", "/page/", "?page", "?s=")
    skip_patterns = _GLOBAL_SKIP + tuple(cfg.link_skip_extra)

    for tag in soup.find_all("a", href=True):
        href: str = tag["href"].strip()
        if not href or href.startswith("#"):
            continue
        full = urljoin(feed_url, href)
        if not full.startswith("http"):
            continue
        if not _is_same_domain(feed_url, full):
            continue

        path = urlparse(full).path.rstrip("/")

        # Depth filter (site-configurable)
        if path.count("/") < cfg.link_min_depth:
            continue

        # Skip patterns
        full_lower = full.lower()
        if any(p in full_lower for p in skip_patterns):
            continue

        # must-contain filter (OR — at least one substring must appear)
        if cfg.link_must_contain and not any(s in full_lower for s in cfg.link_must_contain):
            continue

        normalised = full.split("?")[0].rstrip("/")
        if normalised not in seen:
            seen.add(normalised)
            links.append(normalised)
        if len(links) >= MAX_ARTICLES_PER_SITE:
            break

    return links


def _extract_article_content(html: str, content_selector: str | None = None) -> tuple[str, str]:
    """Return (title, body_text) extracted from article HTML.

    Extraction strategy (in priority order):
    1. Site-specific CSS selector override  — if ``content_selector`` is set
    2. trafilatura                           — handles most news sites automatically
    3. CSS selector heuristics              — tried in order from specific → generic
    """
    # ── Title ─────────────────────────────────────────────────────────────────
    soup = BeautifulSoup(html, "lxml")
    title = ""
    title_tag = soup.find("title")
    if title_tag:
        title = title_tag.get_text(strip=True)
    og_title = soup.find("meta", property="og:title")
    if og_title and og_title.get("content"):
        title = og_title["content"].strip()

    body = ""

    # ── Layer 1: per-site CSS selector override ───────────────────────────────
    if content_selector:
        for tag in soup(["script", "style", "nav", "footer", "header", "aside", "form"]):
            tag.decompose()
        candidates = soup.select(content_selector)
        if candidates:
            best = max(candidates, key=lambda t: len(t.get_text()))
            body = best.get_text(separator=" ", strip=True)

    # ── Layer 2: trafilatura (automatic, handles most news sites) ─────────────
    if not body:
        try:
            import trafilatura
            extracted = trafilatura.extract(
                html,
                include_comments=False,
                include_tables=True,
                no_fallback=False,
            )
            if extracted:
                body = extracted
        except Exception:
            pass  # fall through to layer 3

    # ── Layer 3: CSS selector heuristics fallback ─────────────────────────────
    if not body:
        for tag in soup(["script", "style", "nav", "footer", "header", "aside", "form"]):
            tag.decompose()
        _CONTENT_SELECTORS = [
            "article", "main",
            "[itemprop='articleBody']",
            ".article-content", ".article-body",
            ".story-body", ".story-content",
            ".post-content", ".post-body",
            ".entry-content", ".td-post-content",
            ".article__body", ".article__content",
            ".article-detail",
            "body",
        ]
        for selector in _CONTENT_SELECTORS:
            candidates = soup.select(selector)
            if not candidates:
                continue
            best = max(candidates, key=lambda t: len(t.get_text()))
            text = best.get_text(separator=" ", strip=True)
            if len(text) > 200:
                body = text
                break

    if body:
        body = body[:MAX_CONTENT_CHARS]

    return title, body


def _fetch_one_article(link: str, content_selector: str | None = None) -> dict | None:
    """Fetch and parse a single article URL with retry + exponential backoff.

    Each call creates its own httpx.Client so this is safe to use from multiple threads.
    Returns None if all retries are exhausted.
    """
    for attempt in range(SCRAPER_MAX_RETRIES):
        try:
            time.sleep(SCRAPE_DELAY)
            with httpx.Client(
                headers=_HEADERS,
                timeout=REQUEST_TIMEOUT,
                follow_redirects=True,
                verify=False,
            ) as client:
                resp = client.get(link)
                resp.raise_for_status()
            title, content = _extract_article_content(resp.text, content_selector=content_selector)
            return {
                "url": link,
                "url_hash": compute_url_hash(link),
                "title": title,
                "content": content,
            }
        except httpx.HTTPError as exc:
            wait = 2 ** attempt
            if attempt < SCRAPER_MAX_RETRIES - 1:
                logger.warning(
                    "Failed to fetch article %s (attempt %d/%d), retrying in %ds: %s",
                    link, attempt + 1, SCRAPER_MAX_RETRIES, wait, exc,
                )
                time.sleep(wait)
            else:
                logger.error("Giving up on article %s after %d attempts: %s", link, SCRAPER_MAX_RETRIES, exc)
    return None


def fetch_site_articles(site_url: str, content_selector: str | None = None) -> list[dict]:
    """Fetch articles from a news site and return a list of article dicts.

    Each dict contains: {url, url_hash, title, content}
    Article fetches run in parallel (up to SCRAPER_MAX_WORKERS threads), each
    with retry + exponential backoff. Network errors are logged per-article.

    ``content_selector`` is an optional CSS selector override for this site
    (stored in the DB). When set it takes precedence over the built-in
    per-site selector from SITE_CONFIGS.
    """
    articles: list[dict] = []

    # Look up per-site config (falls back to generic defaults)
    domain = urlparse(site_url).netloc
    cfg = SITE_CONFIGS.get(domain, _SiteConfig())

    # Build feed URL: use site-config feed_path unless the user stored a
    # specific path in site_url (i.e. it already has a non-root path).
    parsed = urlparse(site_url)
    if parsed.path in ("", "/"):
        feed_url = f"{parsed.scheme}://{parsed.netloc}{cfg.feed_path}"
    else:
        feed_url = site_url  # user-supplied path takes precedence

    # DB selector overrides built-in config; config overrides generic auto
    effective_selector = content_selector or cfg.content_selector

    logger.info(
        "Scraping %s  feed=%s  selector=%r",
        domain, feed_url, effective_selector,
    )

    try:
        with httpx.Client(headers=_HEADERS, timeout=REQUEST_TIMEOUT, follow_redirects=True, verify=False) as client:
            home_resp = client.get(feed_url)
            home_resp.raise_for_status()
            article_links = _extract_article_links(feed_url, home_resp.text, site_cfg=cfg)

        logger.info("Fetching %d articles from %s (workers=%d)", len(article_links), feed_url, SCRAPER_MAX_WORKERS)
        with ThreadPoolExecutor(max_workers=SCRAPER_MAX_WORKERS) as pool:
            futures = {
                pool.submit(_fetch_one_article, link, effective_selector): link
                for link in article_links
            }
            for future in as_completed(futures):
                result = future.result()
                if result is not None:
                    articles.append(result)

    except httpx.HTTPError as exc:
        logger.error("Failed to fetch feed %s: %s", feed_url, exc)

    return articles
