"""LLM accuracy benchmark: measures Precision, Recall, and F1 of gemma4 celebrity extraction
against hand-labelled ground truth in benchmarks/fixtures/articles.json.

Usage:
    python -m benchmarks.llm_benchmark
    python -m benchmarks.llm_benchmark --verbose
"""

import argparse
import json
import sys
import time
from collections import defaultdict
from datetime import datetime
from pathlib import Path

# Allow running as `python -m benchmarks.llm_benchmark` from project root
sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from utils.llm import extract_celebrities

FIXTURES_PATH = Path(__file__).parent / "fixtures" / "articles.json"
RESULTS_DIR = Path(__file__).parent / "results"


def _normalise(name: str) -> str:
    return name.lower().strip()


def _evaluate_article(predicted: list[dict], expected: list[dict]) -> dict:
    """Compute TP, FP, FN for a single article, broken down by category."""
    pred_set = {_normalise(p["name"]) for p in predicted}
    exp_map = {_normalise(e["name"]): e["category"] for e in expected}

    tp_names = pred_set & set(exp_map.keys())
    fp_names = pred_set - set(exp_map.keys())
    fn_names = set(exp_map.keys()) - pred_set

    per_category: dict[str, dict] = defaultdict(lambda: {"tp": 0, "fp": 0, "fn": 0})

    for name in tp_names:
        cat = exp_map[name]
        per_category[cat]["tp"] += 1

    for p in predicted:
        if _normalise(p["name"]) in fp_names:
            per_category[p["category"]]["fp"] += 1

    for name in fn_names:
        cat = exp_map[name]
        per_category[cat]["fn"] += 1

    return dict(per_category)


def _aggregate(per_category_list: list[dict]) -> dict:
    totals: dict[str, dict] = defaultdict(lambda: {"tp": 0, "fp": 0, "fn": 0})
    for article_cats in per_category_list:
        for cat, counts in article_cats.items():
            totals[cat]["tp"] += counts["tp"]
            totals[cat]["fp"] += counts["fp"]
            totals[cat]["fn"] += counts["fn"]
    return dict(totals)


def _compute_metrics(tp: int, fp: int, fn: int) -> tuple[float, float, float]:
    precision = tp / (tp + fp) if (tp + fp) > 0 else 0.0
    recall = tp / (tp + fn) if (tp + fn) > 0 else 0.0
    f1 = (
        2 * precision * recall / (precision + recall)
        if (precision + recall) > 0
        else 0.0
    )
    return round(precision, 4), round(recall, 4), round(f1, 4)


def run_benchmark(verbose: bool = False) -> dict:
    fixtures = json.loads(FIXTURES_PATH.read_text())
    per_article_results = []
    per_article_breakdown = []
    latencies_ms: list[int] = []

    print(f"Running LLM benchmark on {len(fixtures)} articles...\n")

    for i, fixture in enumerate(fixtures, 1):
        url = fixture.get("url", f"article_{i}")
        text = fixture.get("text", "").strip()
        expected = fixture.get("expected", [])

        # If no inline text, fetch the article from the URL
        if not text and url.startswith("http"):
            try:
                import httpx
                from utils.scraper import _extract_article_content, _HEADERS
                with httpx.Client(
                    headers=_HEADERS, timeout=30,
                    follow_redirects=True, verify=False,
                ) as client:
                    resp = client.get(url)
                    resp.raise_for_status()
                    fetched_title, fetched_body = _extract_article_content(resp.text)
                    # Prepend the page title so celebrity names that appear only
                    # in the headline (e.g. "Ranveer Singh Box Office...") are
                    # visible to the LLM even when the body text omits them.
                    text = f"{fetched_title}\n\n{fetched_body}".strip()
                if verbose:
                    print(f"[{i}/{len(fixtures)}] Fetched {url} ({len(text)} chars)")
            except Exception as exc:
                print(f"  [WARN] Could not fetch {url}: {exc}")
                continue

        if not text:
            print(f"  [SKIP] No text available for article {i}: {url}")
            continue

        if not expected:
            print(f"  [SKIP] No expected celebrities for article {i}: {url}")
            print(f"         Add expected names in the Benchmark Articles section of the UI.")
            per_article_breakdown.append({
                "url": url,
                "true_positives": 0,
                "false_positives": 0,
                "false_negatives": 0,
                "precision": None,
                "recall": None,
                "f1": None,
                "latency_ms": None,
                "skipped": True,
                "skip_reason": "no_expected",
            })
            continue

        t0 = time.perf_counter()
        predicted = extract_celebrities(text)
        latency_ms = round((time.perf_counter() - t0) * 1000)
        latencies_ms.append(latency_ms)

        article_cats = _evaluate_article(predicted, expected)
        per_article_results.append(article_cats)

        art_tp = sum(v["tp"] for v in article_cats.values())
        art_fp = sum(v["fp"] for v in article_cats.values())
        art_fn = sum(v["fn"] for v in article_cats.values())
        art_p, art_r, art_f1 = _compute_metrics(art_tp, art_fp, art_fn)
        per_article_breakdown.append(
            {
                "url": url,
                "true_positives": art_tp,
                "false_positives": art_fp,
                "false_negatives": art_fn,
                "precision": art_p,
                "recall": art_r,
                "f1": art_f1,
                "latency_ms": latency_ms,
                "predicted_names": [
                    {"name": p["name"], "category": p.get("category", "Other")}
                    for p in predicted
                ],
                "expected_names": [
                    {"name": e["name"], "category": e.get("category", "Other")}
                    for e in expected
                ],
            }
        )

        if verbose:
            print(f"[{i}/{len(fixtures)}] {url} ({latency_ms}ms)")
            print(f"  Expected : {[e['name'] for e in expected]}")
            print(f"  Predicted: {[p['name'] for p in predicted]}")
            print(f"  F1: {art_f1:.2%}")
            print()

    totals = _aggregate(per_article_results)

    overall_tp = sum(v["tp"] for v in totals.values())
    overall_fp = sum(v["fp"] for v in totals.values())
    overall_fn = sum(v["fn"] for v in totals.values())
    overall_p, overall_r, overall_f1 = _compute_metrics(overall_tp, overall_fp, overall_fn)

    # Only include categories that appear in the expected (ground truth) names.
    # FP-only categories (where the LLM hallucinated a category not in expected)
    # still count toward the overall metrics but don't get their own row.
    expected_categories = set()
    for fixture in fixtures:
        for e in fixture.get("expected", []):
            expected_categories.add(e.get("category", "Other"))

    categories = []
    for cat, counts in sorted(totals.items()):
        if cat not in expected_categories:
            continue
        # Absorb FPs from non-expected categories into the first expected category
        p, r, f1 = _compute_metrics(counts["tp"], counts["fp"], counts["fn"])
        categories.append(
            {
                "category": cat,
                "precision": p,
                "recall": r,
                "f1": f1,
                "true_positives": counts["tp"],
                "false_positives": counts["fp"],
                "false_negatives": counts["fn"],
            }
        )

    # Latency stats
    sorted_latencies = sorted(latencies_ms)
    avg_latency_ms = round(sum(sorted_latencies) / len(sorted_latencies)) if sorted_latencies else 0
    p95_idx = max(0, int(len(sorted_latencies) * 0.95) - 1)
    p95_latency_ms = sorted_latencies[p95_idx] if sorted_latencies else 0

    result = {
        "run_at": datetime.utcnow().isoformat(),
        "overall_precision": overall_p,
        "overall_recall": overall_r,
        "overall_f1": overall_f1,
        "total_articles": len(fixtures),
        "avg_latency_ms": avg_latency_ms,
        "p95_latency_ms": p95_latency_ms,
        "categories": categories,
        "per_article": per_article_breakdown,
    }

    # Print summary
    print("=" * 60)
    print("BENCHMARK RESULTS")
    print("=" * 60)
    print(f"Overall  Precision: {overall_p:.2%}  Recall: {overall_r:.2%}  F1: {overall_f1:.2%}")
    print(f"Latency  Avg: {avg_latency_ms}ms  P95: {p95_latency_ms}ms")
    print()
    print(f"{'Category':<12} {'Precision':>10} {'Recall':>8} {'F1':>8} {'TP':>5} {'FP':>5} {'FN':>5}")
    print("-" * 56)
    for c in categories:
        print(
            f"{c['category']:<12} {c['precision']:>10.2%} {c['recall']:>8.2%} {c['f1']:>8.2%}"
            f" {c['true_positives']:>5} {c['false_positives']:>5} {c['false_negatives']:>5}"
        )

    # Save results
    RESULTS_DIR.mkdir(parents=True, exist_ok=True)
    ts = datetime.utcnow().strftime("%Y%m%dT%H%M%S")
    out_path = RESULTS_DIR / f"run_{ts}.json"
    out_path.write_text(json.dumps(result, indent=2))
    print(f"\nResults saved to {out_path}")

    return result


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description="LLM celebrity extraction benchmark")
    parser.add_argument("--verbose", action="store_true", help="Print per-article details")
    args = parser.parse_args()
    run_benchmark(verbose=args.verbose)
