"""Unit tests for the LLM extraction utility (no real Ollama needed)."""

from unittest.mock import MagicMock, patch

import pytest

from utils.llm import _parse_llm_response, _validate_entries, extract_celebrities


# ── _parse_llm_response ────────────────────────────────────────────────────────

def test_parse_valid_json():
    raw = '[{"name": "Taylor Swift", "category": "Music"}]'
    result = _parse_llm_response(raw)
    assert result == [{"name": "Taylor Swift", "category": "Music"}]


def test_parse_strips_markdown_fences():
    raw = '```json\n[{"name": "LeBron James", "category": "Sports"}]\n```'
    result = _parse_llm_response(raw)
    assert result == [{"name": "LeBron James", "category": "Sports"}]


def test_parse_embedded_json_in_prose():
    raw = 'Here are the celebrities: [{"name": "Barack Obama", "category": "Politics"}] Hope that helps!'
    result = _parse_llm_response(raw)
    assert result == [{"name": "Barack Obama", "category": "Politics"}]


def test_parse_empty_array():
    result = _parse_llm_response("[]")
    assert result == []


def test_parse_malformed_returns_empty():
    result = _parse_llm_response("I found no celebrities in this text.")
    assert result == []


def test_parse_unknown_category_defaults_to_other():
    raw = '[{"name": "Some Person", "category": "Athlete"}]'
    result = _parse_llm_response(raw)
    assert result[0]["category"] == "Other"


def test_parse_missing_name_skipped():
    raw = '[{"name": "", "category": "Music"}, {"name": "Adele", "category": "Music"}]'
    result = _parse_llm_response(raw)
    assert len(result) == 1
    assert result[0]["name"] == "Adele"


# ── _validate_entries ──────────────────────────────────────────────────────────

def test_validate_entries_filters_non_dicts():
    result = _validate_entries(["string", 42, {"name": "Valid Person", "category": "TV"}])
    assert len(result) == 1


def test_validate_entries_all_valid_categories():
    for cat in ["Sports", "Music", "Film", "Politics", "TV", "Other"]:
        result = _validate_entries([{"name": "X", "category": cat}])
        assert result[0]["category"] == cat


# ── extract_celebrities (mocked Ollama) ────────────────────────────────────────

def _make_mock_response(json_body: str):
    mock_resp = MagicMock()
    mock_resp.raise_for_status = MagicMock()
    mock_resp.json.return_value = {"response": json_body}
    return mock_resp


def test_extract_celebrities_success():
    with patch("utils.llm.httpx.post") as mock_post:
        mock_post.return_value = _make_mock_response(
            '[{"name": "Beyoncé", "category": "Music"}]'
        )
        result = extract_celebrities("Beyoncé performed at the Super Bowl.")
    assert result == [{"name": "Beyoncé", "category": "Music"}]


def test_extract_celebrities_empty_text_returns_empty():
    result = extract_celebrities("")
    assert result == []

    result = extract_celebrities("   ")
    assert result == []


def test_extract_celebrities_retries_on_http_error():
    import httpx as _httpx

    with patch("utils.llm.httpx.post") as mock_post:
        mock_post.side_effect = [
            _httpx.ConnectError("timeout"),
            _make_mock_response('[{"name": "Chris Rock", "category": "TV"}]'),
        ]
        result = extract_celebrities("Chris Rock appeared on SNL.")
    assert result == [{"name": "Chris Rock", "category": "TV"}]
    assert mock_post.call_count == 2


def test_extract_celebrities_all_retries_fail_returns_empty():
    import httpx as _httpx

    with patch("utils.llm.httpx.post") as mock_post:
        mock_post.side_effect = _httpx.ConnectError("timeout")
        result = extract_celebrities("Some article text.", max_retries=2)
    assert result == []
    assert mock_post.call_count == 2


def test_extract_celebrities_truncates_long_text():
    """Confirm that very long text is truncated and doesn't raise."""
    long_text = "a" * 100_000
    with patch("utils.llm.httpx.post") as mock_post:
        mock_post.return_value = _make_mock_response("[]")
        result = extract_celebrities(long_text)
    assert result == []
    # Verify only truncated text was sent
    prompt_sent = mock_post.call_args[1]["json"]["prompt"]
    assert len(prompt_sent) < 100_000
