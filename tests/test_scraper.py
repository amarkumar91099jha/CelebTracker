import pytest
from utils.scraper import compute_url_hash, _extract_article_links, _extract_article_content


def test_compute_url_hash_is_deterministic():
    url = "https://example.com/article/1"
    assert compute_url_hash(url) == compute_url_hash(url)


def test_compute_url_hash_normalises_trailing_slash():
    assert compute_url_hash("https://example.com/a/") == compute_url_hash("https://example.com/a")


def test_compute_url_hash_normalises_case():
    assert compute_url_hash("https://EXAMPLE.COM/A") == compute_url_hash("https://example.com/a")


def test_compute_url_hash_different_urls_differ():
    assert compute_url_hash("https://example.com/a") != compute_url_hash("https://example.com/b")


def test_extract_article_links_returns_same_domain_only():
    html = """
    <html><body>
      <a href="/politics/story-1">Story 1</a>
      <a href="https://example.com/sports/story-2">Story 2</a>
      <a href="https://otherdomain.com/news/story-3">External</a>
      <a href="#">Anchor</a>
    </body></html>
    """
    links = _extract_article_links("https://example.com", html)
    assert all("otherdomain.com" not in l for l in links)
    assert any("story-1" in l for l in links)
    assert any("story-2" in l for l in links)


def test_extract_article_links_skips_shallow_paths():
    html = '<html><body><a href="https://example.com/about">About</a></body></html>'
    links = _extract_article_links("https://example.com", html)
    assert links == []


def test_extract_article_content_returns_title_and_body():
    html = """
    <html>
      <head><title>Test Article</title></head>
      <body>
        <article>
          <p>Taylor Swift performed at the Grammy Awards last night.</p>
        </article>
      </body>
    </html>
    """
    title, body = _extract_article_content(html)
    assert "Test Article" in title
    assert "Taylor Swift" in body


def test_extract_article_content_strips_scripts():
    html = """
    <html><body>
      <script>alert('xss')</script>
      <article><p>Clean content.</p></article>
    </body></html>
    """
    _, body = _extract_article_content(html)
    assert "alert" not in body
    assert "Clean content" in body


def test_extract_article_content_caps_size(monkeypatch):
    """Body text must be capped at MAX_CONTENT_CHARS characters."""
    import utils.scraper as scraper_mod
    monkeypatch.setattr(scraper_mod, "MAX_CONTENT_CHARS", 50)
    html = "<html><body><article><p>" + "A" * 200 + "</p></article></body></html>"
    _, body = _extract_article_content(html)
    assert len(body) <= 50


def test_fetch_site_articles_fetches_and_parses():
    """Verify that the scraper fetches homepage links and article content."""
    from unittest.mock import MagicMock, patch
    from utils.scraper import fetch_site_articles

    homepage_html = """
    <html><body>
      <a href="https://testnews.com/article/celebrity-story">Story</a>
    </body></html>
    """
    article_html = (
        "<html><head><title>Story</title></head>"
        "<body><article><p>Content here.</p></article></body></html>"
    )

    def mock_get(url, **kwargs):
        resp = MagicMock()
        resp.raise_for_status = MagicMock()
        resp.text = homepage_html if url == "https://testnews.com" else article_html
        return resp

    mock_client = MagicMock()
    mock_client.__enter__ = lambda s: s
    mock_client.__exit__ = MagicMock(return_value=False)
    mock_client.get = mock_get

    with patch("utils.scraper.httpx.Client", return_value=mock_client), \
         patch("utils.scraper.time.sleep"):
        articles = fetch_site_articles("https://testnews.com")

    assert len(articles) == 1
    assert articles[0]["url"] == "https://testnews.com/article/celebrity-story"
    assert articles[0]["title"] == "Story"
    assert "url_hash" in articles[0]


def test_fetch_site_articles_parallel_correct(monkeypatch):
    """Parallel fetch with multiple workers returns the same articles as sequential."""
    from unittest.mock import MagicMock, patch, call
    import utils.scraper as scraper_mod
    from utils.scraper import fetch_site_articles

    homepage_html = """
    <html><body>
      <a href="https://testnews.com/article/s1">S1</a>
      <a href="https://testnews.com/article/s2">S2</a>
      <a href="https://testnews.com/article/s3">S3</a>
    </body></html>
    """

    def make_article_html(slug):
        return f"<html><head><title>{slug}</title></head><body><article><p>{slug} body</p></article></body></html>"

    def mock_get(url, **kwargs):
        resp = MagicMock()
        resp.raise_for_status = MagicMock()
        if url == "https://testnews.com":
            resp.text = homepage_html
        else:
            slug = url.rstrip("/").split("/")[-1]
            resp.text = make_article_html(slug)
        return resp

    mock_client = MagicMock()
    mock_client.__enter__ = lambda s: s
    mock_client.__exit__ = MagicMock(return_value=False)
    mock_client.get = mock_get

    monkeypatch.setattr(scraper_mod, "SCRAPER_MAX_WORKERS", 3)

    with patch("utils.scraper.httpx.Client", return_value=mock_client), \
         patch("utils.scraper.time.sleep"):
        articles = fetch_site_articles("https://testnews.com")

    urls = {a["url"] for a in articles}
    assert urls == {
        "https://testnews.com/article/s1",
        "https://testnews.com/article/s2",
        "https://testnews.com/article/s3",
    }


def test_fetch_one_article_retries_on_failure(monkeypatch):
    """_fetch_one_article retries failing requests and succeeds on third attempt."""
    import httpx
    from unittest.mock import MagicMock, patch
    import utils.scraper as scraper_mod
    from utils.scraper import _fetch_one_article

    monkeypatch.setattr(scraper_mod, "SCRAPER_MAX_RETRIES", 3)

    call_count = 0

    def mock_get(url, **kwargs):
        nonlocal call_count
        call_count += 1
        resp = MagicMock()
        resp.raise_for_status = MagicMock()
        if call_count < 3:
            raise httpx.ConnectError("timeout")
        resp.text = "<html><head><title>Success</title></head><body><article><p>body</p></article></body></html>"
        return resp

    mock_client = MagicMock()
    mock_client.__enter__ = lambda s: s
    mock_client.__exit__ = MagicMock(return_value=False)
    mock_client.get = mock_get

    with patch("utils.scraper.httpx.Client", return_value=mock_client), \
         patch("utils.scraper.time.sleep"):
        result = _fetch_one_article("https://testnews.com/article/retry-test")

    assert result is not None
    assert result["title"] == "Success"
    assert call_count == 3


def test_fetch_one_article_returns_none_after_all_retries(monkeypatch):
    """_fetch_one_article returns None when all retries are exhausted."""
    import httpx
    from unittest.mock import MagicMock, patch
    import utils.scraper as scraper_mod
    from utils.scraper import _fetch_one_article

    monkeypatch.setattr(scraper_mod, "SCRAPER_MAX_RETRIES", 2)

    def mock_get(url, **kwargs):
        raise httpx.ConnectError("always fails")

    mock_client = MagicMock()
    mock_client.__enter__ = lambda s: s
    mock_client.__exit__ = MagicMock(return_value=False)
    mock_client.get = mock_get

    with patch("utils.scraper.httpx.Client", return_value=mock_client), \
         patch("utils.scraper.time.sleep"):
        result = _fetch_one_article("https://testnews.com/article/dead")

    assert result is None



def test_compute_url_hash_is_deterministic():
    url = "https://example.com/article/1"
    assert compute_url_hash(url) == compute_url_hash(url)


def test_compute_url_hash_normalises_trailing_slash():
    assert compute_url_hash("https://example.com/a/") == compute_url_hash("https://example.com/a")


def test_compute_url_hash_normalises_case():
    assert compute_url_hash("https://EXAMPLE.COM/A") == compute_url_hash("https://example.com/a")


def test_compute_url_hash_different_urls_differ():
    assert compute_url_hash("https://example.com/a") != compute_url_hash("https://example.com/b")


def test_extract_article_links_returns_same_domain_only():
    html = """
    <html><body>
      <a href="/politics/story-1">Story 1</a>
      <a href="https://example.com/sports/story-2">Story 2</a>
      <a href="https://otherdomain.com/news/story-3">External</a>
      <a href="#">Anchor</a>
    </body></html>
    """
    links = _extract_article_links("https://example.com", html)
    assert all("otherdomain.com" not in l for l in links)
    assert any("story-1" in l for l in links)
    assert any("story-2" in l for l in links)


def test_extract_article_links_skips_shallow_paths():
    html = '<html><body><a href="https://example.com/about">About</a></body></html>'
    links = _extract_article_links("https://example.com", html)
    assert links == []


def test_extract_article_content_returns_title_and_body():
    html = """
    <html>
      <head><title>Test Article</title></head>
      <body>
        <article>
          <p>Taylor Swift performed at the Grammy Awards last night.</p>
        </article>
      </body>
    </html>
    """
    title, body = _extract_article_content(html)
    assert "Test Article" in title
    assert "Taylor Swift" in body


def test_extract_article_content_strips_scripts():
    html = """
    <html><body>
      <script>alert('xss')</script>
      <article><p>Clean content.</p></article>
    </body></html>
    """
    _, body = _extract_article_content(html)
    assert "alert" not in body
    assert "Clean content" in body


def test_fetch_site_articles_fetches_and_parses():
    """Verify that the scraper fetches homepage links and article content."""
    from unittest.mock import MagicMock, patch
    from utils.scraper import fetch_site_articles

    homepage_html = """
    <html><body>
      <a href="https://testnews.com/article/celebrity-story">Story</a>
    </body></html>
    """
    article_html = (
        "<html><head><title>Story</title></head>"
        "<body><article><p>Content here.</p></article></body></html>"
    )

    def mock_get(url, **kwargs):
        resp = MagicMock()
        resp.raise_for_status = MagicMock()
        resp.text = homepage_html if url == "https://testnews.com" else article_html
        return resp

    mock_client = MagicMock()
    mock_client.__enter__ = lambda s: s
    mock_client.__exit__ = MagicMock(return_value=False)
    mock_client.get = mock_get

    with patch("utils.scraper.httpx.Client", return_value=mock_client), \
         patch("utils.scraper.time.sleep"):
        articles = fetch_site_articles("https://testnews.com")

    assert len(articles) == 1
    assert articles[0]["url"] == "https://testnews.com/article/celebrity-story"
    assert articles[0]["title"] == "Story"
    assert "url_hash" in articles[0]
