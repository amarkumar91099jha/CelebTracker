import { useState, useCallback, useEffect, useRef } from "react";
import { useFetch, post } from "../api";

const STATUS_COLOR = { running: "#f59e0b", done: "#22c55e", failed: "#ef4444" };

export default function ScraperControl() {
    const [refresh, setRefresh] = useState(0);
    const { data: runs, loading, error } = useFetch("/scraper/runs?limit=20", [refresh]);
    const [triggering, setTriggering] = useState(false);
    const [runError, setRunError] = useState(null);
    const pollRef = useRef(null);

    const reload = useCallback(() => setRefresh((r) => r + 1), []);

    // Stop polling as soon as no run is "running"
    const hasRunning = runs?.some((r) => r.status === "running");
    useEffect(() => {
        if (!hasRunning && pollRef.current) {
            clearInterval(pollRef.current);
            pollRef.current = null;
        }
    }, [hasRunning]);

    const handleRun = async () => {
        setRunError(null);
        setTriggering(true);
        try {
            await post("/scraper/run");
            reload();
            // Poll every 10s; stops automatically once run finishes (max 10 min safety cap)
            if (pollRef.current) clearInterval(pollRef.current);
            pollRef.current = setInterval(() => setRefresh((r) => r + 1), 10_000);
            setTimeout(() => {
                if (pollRef.current) { clearInterval(pollRef.current); pollRef.current = null; }
            }, 600_000);
        } catch (err) {
            setRunError(err.message);
        } finally {
            setTriggering(false);
        }
    };

    return (
        <div>
            <div className="scraper-header">
                <h2 className="section-title">Scraper Control</h2>
                <button
                    className="run-btn"
                    onClick={handleRun}
                    disabled={triggering || hasRunning}
                >
                    {triggering || hasRunning ? "Running…" : "Run Scraper Now"}
                </button>
                <button className="refresh-btn" onClick={reload}>
                    Refresh
                </button>
            </div>

            {runError && <p className="error">{runError}</p>}

            {loading && <p>Loading…</p>}
            {error && <p className="error">{error}</p>}

            {runs && (
                <table className="data-table">
                    <thead>
                        <tr>
                            <th>ID</th>
                            <th>Started</th>
                            <th>Finished</th>
                            <th>Status</th>
                            <th>Found</th>
                            <th>New</th>
                            <th>Error</th>
                        </tr>
                    </thead>
                    <tbody>
                        {runs.map((run) => (
                            <tr key={run.id}>
                                <td>{run.id}</td>
                                <td>{new Date(run.started_at).toLocaleString()}</td>
                                <td>
                                    {run.finished_at
                                        ? new Date(run.finished_at).toLocaleString()
                                        : "—"}
                                </td>
                                <td>
                                    <span
                                        className="status-badge"
                                        style={{ background: STATUS_COLOR[run.status] ?? "#888" }}
                                    >
                                        {run.status}
                                    </span>
                                </td>
                                <td>{run.articles_found}</td>
                                <td>{run.new_articles}</td>
                                <td style={{ color: "#ef4444", fontSize: "0.8rem" }}>
                                    {run.error_message ?? ""}
                                </td>
                            </tr>
                        ))}
                        {runs.length === 0 && (
                            <tr>
                                <td colSpan={7} style={{ textAlign: "center", color: "#888" }}>
                                    No scraping runs yet.
                                </td>
                            </tr>
                        )}
                    </tbody>
                </table>
            )}
        </div>
    );
}
