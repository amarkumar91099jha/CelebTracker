import { useState, useRef, useMemo, useEffect, useCallback, Fragment } from "react";
import { useFetch, post, del } from "../api";
import LeaderboardCompare from "./LeaderboardCompare";

// ── Helpers ───────────────────────────────────────────────────────────────────

const pct = (v) => (v == null ? "—" : `${(v * 100).toFixed(1)}%`);

const f1Color = (f1) => {
    if (f1 == null) return "#64748b";
    if (f1 >= 0.7) return "#22c55e";
    if (f1 >= 0.4) return "#f59e0b";
    return "#ef4444";
};

function F1Bar({ value, max = 1 }) {
    const pctW = max > 0 ? Math.round((value / max) * 100) : 0;
    return (
        <div className="bm-f1-bar-wrap">
            <div className="bm-f1-bar-fill" style={{ width: `${pctW}%`, background: f1Color(value) }} />
            <span className="bm-f1-bar-label">{pct(value)}</span>
        </div>
    );
}

function TrendArrow({ current, previous }) {
    if (previous == null || current == null) return null;
    const delta = current - previous;
    if (Math.abs(delta) < 0.001) return <span className="bm-trend neutral">→</span>;
    return delta > 0
        ? <span className="bm-trend up">▲ +{pct(delta)}</span>
        : <span className="bm-trend down">▼ {pct(delta)}</span>;
}

function MetricRing({ value, label, highlight }) {
    const radius = 36;
    const circumference = 2 * Math.PI * radius;
    const fill = value != null ? Math.max(0, Math.min(1, value)) : 0;
    const dash = fill * circumference;
    const color = highlight ? f1Color(value) : "#6366f1";
    return (
        <div className="bm-ring-card">
            <svg width="96" height="96" viewBox="0 0 96 96">
                <circle cx="48" cy="48" r={radius} fill="none" stroke="#1e293b" strokeWidth="8" />
                <circle
                    cx="48" cy="48" r={radius}
                    fill="none"
                    stroke={color}
                    strokeWidth="8"
                    strokeDasharray={`${dash} ${circumference}`}
                    strokeLinecap="round"
                    transform="rotate(-90 48 48)"
                    style={{ transition: "stroke-dasharray 0.6s ease" }}
                />
                <text x="48" y="53" textAnchor="middle" fill={color} fontSize="14" fontWeight="700">
                    {pct(value)}
                </text>
            </svg>
            <div className="bm-ring-label">{label}</div>
        </div>
    );
}

// ── ArticleManager ────────────────────────────────────────────────────────────

const CATEGORIES = ["Other", "Sports", "Music", "Film", "Politics", "TV"];

// TagInput — combobox-style chip input
function TagInput({ tags, onChange }) {
    const [draft, setDraft] = useState("");
    const inputRef = useRef(null);

    const addTag = (raw) => {
        const name = raw.trim().replace(/^["'\s]+|["'\s]+$/g, "");
        if (!name) return;
        if (!tags.find((t) => t.name.toLowerCase() === name.toLowerCase())) {
            onChange([...tags, { name, category: "Other" }]);
        }
        setDraft("");
    };

    const removeTag = (idx) => onChange(tags.filter((_, i) => i !== idx));

    const setCat = (idx, cat) =>
        onChange(tags.map((t, i) => (i === idx ? { ...t, category: cat } : t)));

    const handleKeyDown = (e) => {
        if (e.key === "Enter" || e.key === ",") {
            e.preventDefault();
            addTag(draft);
        } else if (e.key === "Backspace" && draft === "" && tags.length > 0) {
            removeTag(tags.length - 1);
        }
    };

    return (
        <div className="bm-tag-input" onClick={() => inputRef.current?.focus()}>
            {tags.map((t, i) => (
                <span key={i} className="bm-tag">
                    <span className="bm-tag-name">{t.name}</span>
                    <select
                        className="bm-tag-cat"
                        value={t.category}
                        onChange={(e) => { e.stopPropagation(); setCat(i, e.target.value); }}
                        onClick={(e) => e.stopPropagation()}
                        title="Category"
                    >
                        {CATEGORIES.map((c) => <option key={c}>{c}</option>)}
                    </select>
                    <button
                        className="bm-tag-remove"
                        onClick={(e) => { e.stopPropagation(); removeTag(i); }}
                        title="Remove"
                    >×</button>
                </span>
            ))}
            <input
                ref={inputRef}
                className="bm-tag-draft"
                type="text"
                placeholder={tags.length === 0 ? "Type a name, press Enter or , to add…" : "Add another…"}
                value={draft}
                onChange={(e) => setDraft(e.target.value)}
                onKeyDown={handleKeyDown}
                onBlur={() => addTag(draft)}
            />
        </div>
    );
}

function ArticleManager() {
    const [refreshKey, setRefreshKey] = useState(0);
    const { data: articles, loading } = useFetch("/benchmark/articles", [refreshKey]);
    const [url, setUrl] = useState("");
    const [tags, setTags] = useState([]);
    const [adding, setAdding] = useState(false);
    const [addError, setAddError] = useState(null);

    const handleAdd = async () => {
        if (!url.trim()) return;
        setAdding(true);
        setAddError(null);
        try {
            await post("/benchmark/articles", { url: url.trim(), expected: tags });
            setUrl("");
            setTags([]);
            setRefreshKey((k) => k + 1);
        } catch (e) {
            setAddError(e.message);
        } finally {
            setAdding(false);
        }
    };

    const handleRemove = async (idx) => {
        try {
            await del(`/benchmark/articles/${idx}`);
            setRefreshKey((k) => k + 1);
        } catch (_) { }
    };

    return (
        <div className="bm-article-manager">
            <h3 className="bm-section-heading" style={{ marginTop: 0 }}>Benchmark Articles</h3>

            {/* Add row */}
            <div className="bm-add-row">
                <input
                    className="bm-input bm-input-url"
                    type="url"
                    placeholder="https://example.com/article"
                    value={url}
                    onChange={(e) => setUrl(e.target.value)}
                    onKeyDown={(e) => e.key === "Enter" && handleAdd()}
                />
                <TagInput tags={tags} onChange={setTags} />
                <button
                    className="run-btn"
                    onClick={handleAdd}
                    disabled={adding || !url.trim()}
                >
                    {adding ? "Adding…" : "+ Add"}
                </button>
            </div>
            {addError && <p className="error" style={{ fontSize: "0.82rem", marginTop: "0.3rem" }}>{addError}</p>}
            <p className="bm-hint">
                <strong style={{ color: "#f59e0b" }}>Expected names drive the score.</strong> Type a name and press <kbd>Enter</kbd> or <kbd>,</kbd> to add it as a tag. Each tag has its own category. Articles with no names are skipped.
            </p>

            {/* Article list */}
            {loading && <p style={{ color: "#64748b", fontSize: "0.85rem" }}>Loading…</p>}
            {!loading && articles && articles.length === 0 && (
                <p style={{ color: "#475569", fontSize: "0.85rem" }}>No articles yet — add a URL above.</p>
            )}
            {articles && articles.length > 0 && (
                <table className="data-table">
                    <thead>
                        <tr>
                            <th>#</th>
                            <th>URL</th>
                            <th>Expected celebrities</th>
                            <th></th>
                        </tr>
                    </thead>
                    <tbody>
                        {articles.map((a, i) => (
                            <tr key={i}>
                                <td style={{ color: "#475569", width: "2rem" }}>{i + 1}</td>
                                <td style={{ maxWidth: "320px", overflow: "hidden", textOverflow: "ellipsis", whiteSpace: "nowrap" }} title={a.url}>
                                    <a href={a.url} target="_blank" rel="noreferrer" className="bm-article-link">{a.url}</a>
                                </td>
                                <td>
                                    {a.expected?.length
                                        ? a.expected.map((e, ei) => (
                                            <span key={ei} className="bm-tag bm-tag-readonly">
                                                <span className="bm-tag-name">{e.name}</span>
                                                <span className="bm-tag-cat-label">{e.category}</span>
                                            </span>
                                        ))
                                        : <span style={{ color: "#475569" }}>—</span>}
                                </td>
                                <td style={{ width: "2rem" }}>
                                    <button className="bm-del-btn" onClick={() => handleRemove(i)} title="Remove article">✕</button>
                                </td>
                            </tr>
                        ))}
                    </tbody>
                </table>
            )}
        </div>
    );
}

// ── RunBenchmarkButton ────────────────────────────────────────────────────────

function RunBenchmarkButton({ onDone }) {
    const [status, setStatus] = useState("idle");
    const [error, setError] = useState(null);
    const [elapsed, setElapsed] = useState(0);
    const pollRef = useRef(null);
    const timerRef = useRef(null);

    const stopAll = useCallback(() => {
        if (pollRef.current) { clearInterval(pollRef.current); pollRef.current = null; }
        if (timerRef.current) { clearInterval(timerRef.current); timerRef.current = null; }
    }, []);

    useEffect(() => () => stopAll(), [stopAll]);

    const handleRun = async () => {
        setStatus("running");
        setError(null);
        setElapsed(0);
        const start = Date.now();
        timerRef.current = setInterval(() => setElapsed(Math.floor((Date.now() - start) / 1000)), 1000);
        try {
            await post("/benchmark/run");
            pollRef.current = setInterval(async () => {
                try {
                    const res = await fetch("/benchmark/run/status");
                    const data = await res.json();
                    if (data.status === "done") {
                        stopAll();
                        setStatus("done");
                        onDone();
                    } else if (data.status === "failed") {
                        stopAll();
                        setStatus("failed");
                        setError(data.error || "Benchmark failed");
                    }
                } catch (_) { }
            }, 5000);
        } catch (err) {
            stopAll();
            setStatus("failed");
            setError(err.message);
        }
    };

    return (
        <div style={{ display: "flex", alignItems: "center", gap: "0.75rem", flexWrap: "wrap" }}>
            <button className="run-btn" onClick={handleRun} disabled={status === "running"}>
                {status === "running"
                    ? <><span className="bm-pulse-dot" />&nbsp;Running&hellip; {elapsed}s</>
                    : "Run Benchmark"}
            </button>
            {status === "done" && <span style={{ color: "#22c55e", fontSize: "0.85rem" }}>&#x2713; Done</span>}
            {error && <span className="error" style={{ fontSize: "0.85rem" }}>{error}</span>}
        </div>
    );
}

// ── CategoryTable ─────────────────────────────────────────────────────────────

function CategoryTable({ categories }) {
    return (
        <table className="data-table">
            <thead>
                <tr>
                    <th>Category</th>
                    <th>F1</th>
                    <th>Precision</th>
                    <th>Recall</th>
                    <th title="True Positives">TP</th>
                    <th title="False Positives">FP</th>
                    <th title="False Negatives">FN</th>
                </tr>
            </thead>
            <tbody>
                {categories.map((c) => (
                    <tr key={c.category}>
                        <td>
                            <span className={`cat-badge cat-${c.category.toLowerCase()}`}>
                                {c.category}
                            </span>
                        </td>
                        <td style={{ minWidth: "130px" }}>
                            <F1Bar value={c.f1} />
                        </td>
                        <td>{pct(c.precision)}</td>
                        <td>{pct(c.recall)}</td>
                        <td style={{ color: "#22c55e" }}>{c.true_positives}</td>
                        <td style={{ color: "#ef4444" }}>{c.false_positives}</td>
                        <td style={{ color: "#f59e0b" }}>{c.false_negatives}</td>
                    </tr>
                ))}
            </tbody>
        </table>
    );
}

// ── PerArticleTable ───────────────────────────────────────────────────────────

function PerArticleTable({ articles }) {
    const [sortKey, setSortKey] = useState("f1");
    const [sortAsc, setSortAsc] = useState(true);
    const [expanded, setExpanded] = useState(null);

    const sorted = useMemo(() => {
        return [...articles].sort((a, b) => {
            const av = a[sortKey] ?? 0;
            const bv = b[sortKey] ?? 0;
            return sortAsc ? av - bv : bv - av;
        });
    }, [articles, sortKey, sortAsc]);

    const toggleSort = (key) => {
        if (sortKey === key) setSortAsc((v) => !v);
        else { setSortKey(key); setSortAsc(false); }
    };

    const SortTh = ({ label, k }) => (
        <th
            style={{ cursor: "pointer", userSelect: "none" }}
            onClick={() => toggleSort(k)}
        >
            {label} {sortKey === k ? (sortAsc ? "▲" : "▼") : ""}
        </th>
    );

    // Build name match status for a single article row
    const getNameStatuses = (art) => {
        if (!art.predicted_names && !art.expected_names) return [];
        const predicted = art.predicted_names || [];
        const expected = art.expected_names || [];
        const expSet = new Set(expected.map((e) => e.name.toLowerCase().trim()));
        const predSet = new Set(predicted.map((p) => p.name.toLowerCase().trim()));
        const rows = [];
        // True positives + false positives from predicted
        for (const p of predicted) {
            const key = p.name.toLowerCase().trim();
            const isTP = expSet.has(key);
            rows.push({ name: p.name, category: p.category, status: isTP ? "tp" : "fp" });
        }
        // False negatives from expected
        for (const e of expected) {
            const key = e.name.toLowerCase().trim();
            if (!predSet.has(key)) {
                rows.push({ name: e.name, category: e.category, status: "fn" });
            }
        }
        return rows;
    };

    return (
        <table className="data-table">
            <thead>
                <tr>
                    <th></th>
                    <th>Article URL</th>
                    <SortTh label="F1" k="f1" />
                    <SortTh label="TP" k="true_positives" />
                    <SortTh label="FP" k="false_positives" />
                    <SortTh label="FN" k="false_negatives" />
                    <SortTh label="Latency" k="latency_ms" />
                </tr>
            </thead>
            <tbody>
                {sorted.map((a, i) => {
                    const hasNames = (a.predicted_names?.length || 0) + (a.expected_names?.length || 0) > 0;
                    const isExpanded = expanded === i;
                    const nameStatuses = isExpanded ? getNameStatuses(a) : [];
                    return (
                        <Fragment key={i}>
                            <tr
                                style={{
                                    ...(a.skipped ? { opacity: 0.55 } : {}),
                                    cursor: hasNames ? "pointer" : "default",
                                }}
                                onClick={() => hasNames && setExpanded(isExpanded ? null : i)}
                            >
                                <td style={{ width: "1.5rem", textAlign: "center", color: "#475569" }}>
                                    {hasNames ? (isExpanded ? "▾" : "▸") : ""}
                                </td>
                                <td
                                    style={{ maxWidth: "260px", overflow: "hidden", textOverflow: "ellipsis", whiteSpace: "nowrap" }}
                                    title={a.url}
                                >
                                    {a.url}
                                </td>
                                <td style={{ minWidth: "110px" }}>
                                    {a.skipped
                                        ? <span className="bm-skip-badge" title="No expected celebrities — add them in Benchmark Articles">not scored</span>
                                        : <F1Bar value={a.f1} />}
                                </td>
                                <td style={{ color: "#22c55e" }}>{a.skipped ? "—" : a.true_positives}</td>
                                <td style={{ color: "#ef4444" }}>{a.skipped ? "—" : a.false_positives}</td>
                                <td style={{ color: "#f59e0b" }}>{a.skipped ? "—" : a.false_negatives}</td>
                                <td style={{ color: "#64748b" }}>{a.latency_ms != null ? `${a.latency_ms}ms` : "\u2014"}</td>
                            </tr>
                            {isExpanded && nameStatuses.length > 0 && (
                                <tr key={`${i}-names`}>
                                    <td colSpan={7} style={{ padding: "0.5rem 1rem 0.75rem 2.5rem", background: "#0f172a" }}>
                                        <div className="bm-names-grid">
                                            {nameStatuses.map((n, ni) => (
                                                <span key={ni} className={`bm-name-chip bm-name-${n.status}`}>
                                                    <span className="bm-name-icon">
                                                        {n.status === "tp" ? "✓" : n.status === "fp" ? "+" : "✗"}
                                                    </span>
                                                    {n.name}
                                                    <span className="bm-name-cat">{n.category}</span>
                                                </span>
                                            ))}
                                        </div>
                                    </td>
                                </tr>
                            )}
                        </Fragment>
                    );
                })}
            </tbody>
        </table>
    );
}

// ── DetectionScoreboard ───────────────────────────────────────────────────────

function DetectionScoreboard({ perArticle }) {
    // Aggregate all predicted + expected names across all articles
    const board = useMemo(() => {
        const map = {};
        for (const art of perArticle) {
            if (art.skipped) continue;
            const expSet = new Set(
                (art.expected_names || []).map((e) => e.name.toLowerCase().trim())
            );
            const predSet = new Set(
                (art.predicted_names || []).map((p) => p.name.toLowerCase().trim())
            );
            for (const p of art.predicted_names || []) {
                const key = p.name.toLowerCase().trim();
                if (!map[key]) map[key] = { name: p.name, category: p.category, tp: 0, fp: 0, fn: 0, articles: 0 };
                map[key].articles++;
                if (expSet.has(key)) map[key].tp++;
                else map[key].fp++;
            }
            for (const e of art.expected_names || []) {
                const key = e.name.toLowerCase().trim();
                if (!predSet.has(key)) {
                    if (!map[key]) map[key] = { name: e.name, category: e.category, tp: 0, fp: 0, fn: 0, articles: 0 };
                    map[key].fn++;
                    map[key].articles++;
                }
            }
        }
        return Object.values(map).sort((a, b) => (b.tp + b.fp + b.fn) - (a.tp + a.fp + a.fn));
    }, [perArticle]);

    if (board.length === 0) return null;

    return (
        <>
            <h3 className="bm-section-heading">Detection Scoreboard</h3>
            <p style={{ color: "#64748b", fontSize: "0.82rem", marginBottom: "0.6rem" }}>
                All celebrity names detected across benchmark articles.
                <span className="bm-name-chip bm-name-tp" style={{ marginLeft: "0.5rem" }}>✓ TP</span>
                <span className="bm-name-chip bm-name-fp" style={{ marginLeft: "0.3rem" }}>+ FP</span>
                <span className="bm-name-chip bm-name-fn" style={{ marginLeft: "0.3rem" }}>✗ FN</span>
            </p>
            <table className="data-table">
                <thead>
                    <tr>
                        <th>Celebrity</th>
                        <th>Category</th>
                        <th>Status</th>
                        <th title="True Positives">TP</th>
                        <th title="False Positives">FP</th>
                        <th title="False Negatives (missed)">FN</th>
                        <th title="Total articles where this name appeared">Articles</th>
                    </tr>
                </thead>
                <tbody>
                    {board.map((b, i) => {
                        const status =
                            b.tp > 0 && b.fp === 0 && b.fn === 0 ? "tp"
                                : b.fn > 0 ? "fn"
                                    : "fp";
                        return (
                            <tr key={i}>
                                <td>
                                    <strong style={{ color: status === "tp" ? "#22c55e" : status === "fn" ? "#f59e0b" : "#ef4444" }}>
                                        {b.name}
                                    </strong>
                                </td>
                                <td>
                                    <span className={`cat-badge cat-${b.category.toLowerCase()}`}>{b.category}</span>
                                </td>
                                <td>
                                    <span className={`bm-name-chip bm-name-${status}`} style={{ fontSize: "0.75rem" }}>
                                        {status === "tp" ? "✓ Match" : status === "fp" ? "+ Extra" : "✗ Missed"}
                                    </span>
                                </td>
                                <td style={{ color: "#22c55e" }}>{b.tp}</td>
                                <td style={{ color: "#ef4444" }}>{b.fp}</td>
                                <td style={{ color: "#f59e0b" }}>{b.fn}</td>
                                <td style={{ color: "#64748b" }}>{b.articles}</td>
                            </tr>
                        );
                    })}
                </tbody>
            </table>
        </>
    );
}

// ── HistoryTable ──────────────────────────────────────────────────────────────

function HistoryTable({ history }) {
    return (
        <table className="data-table">
            <thead>
                <tr>
                    <th>Run At</th>
                    <th>F1</th>
                    <th>Trend</th>
                    <th>Precision</th>
                    <th>Recall</th>
                    <th>Articles</th>
                </tr>
            </thead>
            <tbody>
                {history.map((h, i) => (
                    <tr key={i}>
                        <td style={{ whiteSpace: "nowrap" }}>{new Date(h.run_at + "Z").toLocaleString()}</td>
                        <td><strong style={{ color: f1Color(h.overall_f1) }}>{pct(h.overall_f1)}</strong></td>
                        <td><TrendArrow current={h.overall_f1} previous={history[i + 1]?.overall_f1} /></td>
                        <td>{pct(h.overall_precision)}</td>
                        <td>{pct(h.overall_recall)}</td>
                        <td>{h.total_articles}</td>
                    </tr>
                ))}
            </tbody>
        </table>
    );
}

// ── BenchmarkTab ──────────────────────────────────────────────────────────────

export default function BenchmarkTab() {
    const [refreshKey, setRefreshKey] = useState(0);
    const { data, loading, error } = useFetch("/benchmark/latest", [refreshKey]);
    const { data: history } = useFetch("/benchmark/history", [refreshKey]);

    const runAt = useMemo(
        () => (data?.run_at ? new Date(data.run_at + "Z").toLocaleString() : null),
        [data?.run_at]
    );

    if (loading)
        return (
            <div className="bm-loading">
                <div className="bm-spinner" />
                <span>Loading benchmark results&hellip;</span>
            </div>
        );

    if (error)
        return (
            <div>
                <h2 className="section-title">Benchmark</h2>
                <ArticleManager />
                <hr className="bm-section-sep" />
                <div className="bm-empty-state">
                    <p>No benchmark results yet — add articles above, then run.</p>
                    <p style={{ color: "#64748b", fontSize: "0.82rem", marginTop: "0.35rem" }}>
                        Or via CLI: <code>python -m benchmarks.llm_benchmark</code>
                    </p>
                </div>
                <RunBenchmarkButton onDone={() => setRefreshKey((k) => k + 1)} />
                <LeaderboardCompare />
            </div>
        );

    return (
        <div>
            <ArticleManager />
            <hr className="bm-section-sep" />

            <div className="scraper-header">
                <div>
                    <h2 className="section-title">LLM Accuracy Benchmark</h2>
                    <p className="bm-meta">
                        Last run: <strong>{runAt}</strong>
                        &nbsp;&middot;&nbsp;{data.total_articles} article{data.total_articles !== 1 ? "s" : ""}
                        {data.avg_latency_ms != null && (
                            <>&nbsp;&middot;&nbsp;avg <strong>{data.avg_latency_ms}ms</strong> &nbsp;p95 <strong>{data.p95_latency_ms}ms</strong></>
                        )}
                    </p>
                </div>
                <div style={{ display: "flex", alignItems: "center", gap: "0.75rem", flexWrap: "wrap" }}>
                    <RunBenchmarkButton onDone={() => setRefreshKey((k) => k + 1)} />
                    <a
                        href="/benchmark/latest"
                        download="benchmark_latest.json"
                        className="upload-btn"
                        style={{ textDecoration: "none" }}
                    >
                        &#x2913; Download
                    </a>
                </div>
            </div>

            <div className="bm-rings">
                <MetricRing value={data.overall_precision} label="Precision" />
                <MetricRing value={data.overall_recall} label="Recall" />
                <MetricRing value={data.overall_f1} label="F1 Score" highlight />
                {data.avg_latency_ms != null && (
                    <div className="bm-ring-card bm-latency-card">
                        <div className="bm-latency-value">{data.avg_latency_ms}<span>ms</span></div>
                        <div className="bm-ring-label">Avg Latency</div>
                    </div>
                )}
            </div>

            <h3 className="bm-section-heading">Per-Category Breakdown</h3>
            <CategoryTable categories={data.categories} />

            {data.per_article && data.per_article.length > 0 && (
                <DetectionScoreboard perArticle={data.per_article} />
            )}

            {data.per_article && data.per_article.length > 0 && (
                <details className="bm-details">
                    <summary>
                        Per-article breakdown &mdash; {data.per_article.length} article{data.per_article.length !== 1 ? "s" : ""}
                        &nbsp;<span style={{ color: "#475569", fontWeight: 400 }}>(click to expand, sortable)</span>
                    </summary>
                    <div style={{ marginTop: "0.75rem" }}>
                        <PerArticleTable articles={data.per_article} />
                    </div>
                </details>
            )}

            {history && history.length > 0 && (
                <>
                    <h3 className="bm-section-heading">Run History</h3>
                    <HistoryTable history={history} />
                </>
            )}

            <LeaderboardCompare />
        </div>
    );
}
