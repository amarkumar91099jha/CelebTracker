import { useState, useCallback } from "react";
import { useFetch } from "../api";

const CATEGORIES = ["All", "Sports", "Music", "Film", "Politics", "TV", "Other"];

const BAR_MAX_WIDTH = 300;

export default function Leaderboard() {
    const [category, setCategory] = useState("All");
    const [refresh, setRefresh] = useState(0);

    const path =
        category === "All"
            ? "/celebrities?limit=50"
            : `/celebrities?category=${category}&limit=50`;

    const { data: celebrities, loading, error } = useFetch(path, [category, refresh]);

    const maxScore = celebrities?.length ? Math.max(...celebrities.map((c) => c.score), 1) : 1;

    return (
        <div>
            <div className="leaderboard-header">
                <h2 className="section-title">Celebrity Popularity Leaderboard</h2>
                <div className="category-filter">
                    {CATEGORIES.map((cat) => (
                        <button
                            key={cat}
                            className={`cat-btn ${category === cat ? "active" : ""}`}
                            onClick={() => setCategory(cat)}
                        >
                            {cat}
                        </button>
                    ))}
                </div>
                <button className="refresh-btn" onClick={() => setRefresh((r) => r + 1)}>
                    Refresh
                </button>
            </div>

            {loading && <p>Loading…</p>}
            {error && <p className="error">{error}</p>}

            {celebrities && celebrities.length === 0 && (
                <p style={{ color: "#888" }}>
                    No celebrities found yet. Add a site and run the scraper.
                </p>
            )}

            {celebrities && celebrities.length > 0 && (
                <table className="data-table">
                    <thead>
                        <tr>
                            <th>#</th>
                            <th>Name</th>
                            <th>Category</th>
                            <th>Score (articles)</th>
                            <th>Bar</th>
                        </tr>
                    </thead>
                    <tbody>
                        {celebrities.map((c, i) => (
                            <tr key={c.id}>
                                <td>{i + 1}</td>
                                <td>{c.display_name}</td>
                                <td>
                                    <span className={`cat-badge cat-${c.category.toLowerCase()}`}>
                                        {c.category}
                                    </span>
                                </td>
                                <td>{c.score}</td>
                                <td>
                                    <div
                                        className="score-bar"
                                        style={{
                                            width: `${Math.round((c.score / maxScore) * BAR_MAX_WIDTH)}px`,
                                        }}
                                    />
                                </td>
                            </tr>
                        ))}
                    </tbody>
                </table>
            )}
        </div>
    );
}
