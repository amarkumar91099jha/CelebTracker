import { useState, useEffect, useRef } from "react";
import { post } from "../api";

const CATEGORY_COLORS = {
    Film: "#6366f1",
    Music: "#ec4899",
    Sports: "#22c55e",
    Politics: "#f59e0b",
    TV: "#06b6d4",
    Other: "#94a3b8",
};

function buildManualLeaderboard(fixture) {
    const counts = {};
    for (const article of fixture) {
        for (const celeb of article.manual_celebrities || []) {
            const key = celeb.name.toLowerCase().trim();
            if (!counts[key]) {
                counts[key] = { display_name: celeb.name.trim(), category: celeb.category || "Other", score: 0 };
            }
            counts[key].score += 1;
        }
    }
    return Object.values(counts).sort((a, b) => b.score - a.score);
}

function ScoreBar({ score, max }) {
    const pct = max > 0 ? Math.round((score / max) * 100) : 0;
    return (
        <div className="score-bar-wrap">
            <div className="score-bar-fill" style={{ width: `${pct}%` }} />
            <span className="score-bar-label">{score}</span>
        </div>
    );
}

function CatBadge({ category }) {
    return (
        <span style={{
            background: CATEGORY_COLORS[category] || CATEGORY_COLORS.Other,
            color: "#fff", borderRadius: "4px", padding: "2px 7px", fontSize: "0.75rem",
        }}>
            {category}
        </span>
    );
}

function LeaderboardTable({ entries, maxScore, placeholder }) {
    if (!entries || entries.length === 0) {
        return <p style={{ color: "#64748b", fontStyle: "italic", padding: "0.5rem 0" }}>{placeholder}</p>;
    }
    return (
        <table className="data-table">
            <thead>
                <tr><th>#</th><th>Celebrity</th><th>Category</th><th>Score</th></tr>
            </thead>
            <tbody>
                {entries.map((e, i) => (
                    <tr key={e.display_name}>
                        <td style={{ color: "#64748b" }}>{i + 1}</td>
                        <td>{e.display_name}</td>
                        <td><CatBadge category={e.category} /></td>
                        <td style={{ minWidth: "120px" }}><ScoreBar score={e.score} max={maxScore} /></td>
                    </tr>
                ))}
            </tbody>
        </table>
    );
}

function FixtureUpload({ onParsed }) {
    const [uploading, setUploading] = useState(false);
    const [uploadMsg, setUploadMsg] = useState(null);
    const inputRef = useRef(null);

    const handleFile = async (e) => {
        const file = e.target.files?.[0];
        if (!file) return;
        setUploading(true);
        setUploadMsg(null);
        try {
            const text = await file.text();
            const parsed = JSON.parse(text);
            if (!Array.isArray(parsed)) throw new Error("JSON must be an array.");
            const form = new FormData();
            form.append("file", file);
            const res = await fetch("/benchmark/leaderboard-fixture/upload", { method: "POST", body: form });
            const data = await res.json();
            if (!res.ok) throw new Error(data.detail || "Upload failed");
            setUploadMsg({ ok: true, text: `✓ ${data.articles} articles loaded — "${file.name}"` });
            onParsed(parsed.filter(a => a.url || a.text));
        } catch (err) {
            setUploadMsg({ ok: false, text: err.message });
        } finally {
            setUploading(false);
            if (inputRef.current) inputRef.current.value = "";
        }
    };

    return (
        <div className="fixture-upload-row">
            <label className="upload-label">
                <input ref={inputRef} type="file" accept=".json,application/json"
                    style={{ display: "none" }} onChange={handleFile} disabled={uploading} />
                <span className="upload-btn">{uploading ? "Uploading…" : "Upload fixture JSON"}</span>
            </label>
            {uploadMsg && (
                <span className={uploadMsg.ok ? "upload-ok" : "error"} style={{ fontSize: "0.85rem" }}>
                    {uploadMsg.text}
                </span>
            )}
            <a href="/benchmark/leaderboard-fixture/sample" download="leaderboard_sample_template.json"
                className="upload-btn" style={{ textDecoration: "none" }}>
                Download sample template
            </a>
            <a href="/benchmark/leaderboard-fixture" download="leaderboard_articles.json"
                className="upload-btn" style={{ textDecoration: "none" }}>
                Download current fixture
            </a>
        </div>
    );
}

export default function LeaderboardCompare() {
    const [fixture, setFixture] = useState(null);
    const [manualLb, setManualLb] = useState([]);
    const [job, setJob] = useState(null);
    const [starting, setStarting] = useState(false);
    const pollRef = useRef(null);

    const stopPoll = () => {
        if (pollRef.current) { clearInterval(pollRef.current); pollRef.current = null; }
    };

    const fetchStatus = async () => {
        try {
            const res = await fetch("/benchmark/leaderboard-compare/status");
            const data = await res.json();
            setJob(data);
            if (data.status !== "running") stopPoll();
        } catch (_) { }
    };

    const fetchFixture = async () => {
        try {
            const res = await fetch("/benchmark/leaderboard-fixture");
            if (res.ok) {
                const data = await res.json();
                setFixture(data);
                setManualLb(buildManualLeaderboard(data));
            }
        } catch (_) { }
    };

    useEffect(() => {
        fetchStatus();
        fetchFixture();
        return stopPoll;
    }, []);

    const handleParsed = (parsed) => {
        setFixture(parsed);
        setManualLb(buildManualLeaderboard(parsed));
        setJob(null);
    };

    const handleRun = async () => {
        setStarting(true);
        try {
            await post("/benchmark/leaderboard-compare/run");
            await fetchStatus();
            stopPoll();
            pollRef.current = setInterval(fetchStatus, 6000);
        } catch (err) {
            alert(err.message);
        } finally {
            setStarting(false);
        }
    };

    const isRunning = job?.status === "running";
    const scraperResult = job?.result;
    const hasFixture = fixture && fixture.length > 0;
    const manualMax = manualLb.length > 0 ? Math.max(...manualLb.map(e => e.score)) : 0;
    const scraperMax = scraperResult ? Math.max(0, ...scraperResult.scraper_leaderboard.map(e => e.score)) : 0;

    return (
        <div style={{ marginTop: "2.5rem" }}>
            <div className="scraper-header">
                <div>
                    <h3 className="section-title" style={{ fontSize: "1.1rem" }}>Leaderboard Comparison</h3>
                    <p style={{ color: "#64748b", fontSize: "0.85rem", marginTop: "0.25rem" }}>
                        Upload a fixture JSON to see your manual leaderboard instantly, then run the scraper to compare.
                    </p>
                </div>
                {hasFixture && (
                    <button className="run-btn" onClick={handleRun} disabled={starting || isRunning}>
                        {isRunning ? "Scraping…" : "Run Comparison"}
                    </button>
                )}
            </div>

            <FixtureUpload onParsed={handleParsed} />

            <details className="fixture-summary" style={{ marginTop: "0.5rem" }}>
                <summary>Expected JSON format</summary>
                <pre style={{ marginTop: "0.5rem", fontSize: "0.78rem", color: "#94a3b8", overflowX: "auto" }}>{`[
  {
    "url": "https://example.com/article",
    "text": "Article body text…",
    "manual_celebrities": [
      { "name": "Taylor Swift", "category": "Music" }
    ]
  }
]`}</pre>
            </details>

            {(!fixture || fixture.length === 0) && (
                <div className="fixture-empty-state">
                    No articles loaded yet. Download the sample template, fill it in, and upload it above.
                </div>
            )}

            {hasFixture && (
                <>
                    <div className="compare-columns" style={{ marginTop: "1.5rem" }}>
                        <div className="compare-column">
                            <h4 className="compare-col-title">
                                Manual Leaderboard
                                <span style={{ color: "#475569", fontWeight: 400, marginLeft: "0.5rem", fontSize: "0.8rem" }}>
                                    ({fixture.length} article{fixture.length !== 1 ? "s" : ""})
                                </span>
                            </h4>
                            <LeaderboardTable entries={manualLb} maxScore={manualMax}
                                placeholder="No manual_celebrities found in fixture." />
                        </div>

                        <div className="compare-divider" />

                        <div className="compare-column">
                            <h4 className="compare-col-title">
                                Scraper Leaderboard
                                {isRunning && (
                                    <span style={{ color: "#f59e0b", fontWeight: 400, marginLeft: "0.5rem", fontSize: "0.8rem" }}>
                                        ● scraping…
                                    </span>
                                )}
                            </h4>
                            {!scraperResult && !isRunning && (
                                <p style={{ color: "#475569", fontStyle: "italic" }}>
                                    Click "Run Comparison" to scrape these articles with the LLM.
                                </p>
                            )}
                            {isRunning && <p style={{ color: "#64748b" }}>Processing articles…</p>}
                            {scraperResult && (
                                <LeaderboardTable entries={scraperResult.scraper_leaderboard}
                                    maxScore={scraperMax} placeholder="Scraper found no celebrities." />
                            )}
                        </div>
                    </div>

                    {job && job.status !== "idle" && (
                        <div className="compare-status-bar" style={{ marginTop: "1rem" }}>
                            <span className={`status-dot status-${job.status}`} style={{ marginRight: "0.5rem" }} />
                            <strong>{job.status}</strong>
                            {job.started_at && (
                                <span style={{ color: "#64748b", marginLeft: "0.75rem" }}>
                                    started {new Date(job.started_at + "Z").toLocaleTimeString()}
                                </span>
                            )}
                            {scraperResult && (
                                <span style={{ color: "#64748b", marginLeft: "0.75rem" }}>
                                    · {scraperResult.articles_processed}/{scraperResult.articles_total} articles fetched
                                </span>
                            )}
                            {job.error && <span className="error" style={{ marginLeft: "0.75rem" }}>{job.error}</span>}
                        </div>
                    )}

                    {scraperResult && scraperResult.score_comparison.length > 0 && (
                        <>
                            <h4 className="compare-col-title" style={{ marginTop: "2rem", marginBottom: "0.75rem" }}>
                                Score Comparison
                            </h4>
                            <table className="data-table">
                                <thead>
                                    <tr>
                                        <th>Celebrity</th><th>Category</th>
                                        <th>Manual Score</th><th>Scraper Score</th><th>Status</th>
                                    </tr>
                                </thead>
                                <tbody>
                                    {scraperResult.score_comparison.map((row) => (
                                        <tr key={row.display_name}>
                                            <td>{row.display_name}</td>
                                            <td><CatBadge category={row.category} /></td>
                                            <td style={{ color: row.manual_score > 0 ? "#e2e8f0" : "#475569" }}>
                                                {row.manual_score > 0 ? row.manual_score : "—"}
                                            </td>
                                            <td style={{ color: row.scraper_score > 0 ? "#e2e8f0" : "#475569" }}>
                                                {row.scraper_score > 0 ? row.scraper_score : "—"}
                                            </td>
                                            <td>
                                                {row.status === "match" && <span style={{ color: "#22c55e", fontWeight: 600 }}>✓ Match</span>}
                                                {row.status === "false_negative" && <span style={{ color: "#f59e0b", fontWeight: 600 }}>✗ Missed</span>}
                                                {row.status === "false_positive" && <span style={{ color: "#ef4444", fontWeight: 600 }}>⚠ Extra</span>}
                                            </td>
                                        </tr>
                                    ))}
                                </tbody>
                            </table>
                        </>
                    )}
                </>
            )}
        </div>
    );
}
