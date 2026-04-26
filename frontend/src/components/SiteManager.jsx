import { useState, useCallback } from "react";
import { useFetch, post, del, patch } from "../api";

// Inline editable cell for the CSS selector override
function SelectorCell({ site, onSave }) {
    const [editing, setEditing] = useState(false);
    const [val, setVal] = useState(site.content_selector || "");
    const [saving, setSaving] = useState(false);

    const save = async () => {
        setSaving(true);
        try { await onSave(val.trim()); } finally { setSaving(false); setEditing(false); }
    };

    if (!editing) {
        return (
            <span
                className="selector-cell"
                title="Click to edit"
                onClick={() => setEditing(true)}
            >
                {site.content_selector
                    ? <code className="selector-code">{site.content_selector}</code>
                    : <span className="selector-auto">auto</span>}
                <span className="selector-edit-icon">✎</span>
            </span>
        );
    }
    return (
        <span style={{ display: "flex", gap: "0.3rem", alignItems: "center" }}>
            <input
                autoFocus
                className="bm-input"
                style={{ fontSize: "0.8rem", padding: "0.25rem 0.5rem", width: "180px" }}
                placeholder=".article-content"
                value={val}
                onChange={(e) => setVal(e.target.value)}
                onKeyDown={(e) => { if (e.key === "Enter") save(); if (e.key === "Escape") setEditing(false); }}
            />
            <button className="run-btn" style={{ padding: "0.25rem 0.6rem", fontSize: "0.78rem" }} onClick={save} disabled={saving}>
                {saving ? "…" : "Save"}
            </button>
            <button className="bm-del-btn" onClick={() => setEditing(false)}>✕</button>
        </span>
    );
}

export default function SiteManager() {
    const [refresh, setRefresh] = useState(0);
    const { data: sites, loading, error } = useFetch("/sites", [refresh]);
    const [form, setForm] = useState({ name: "", url: "", content_selector: "" });
    const [submitting, setSubmitting] = useState(false);
    const [formError, setFormError] = useState(null);

    const reload = useCallback(() => setRefresh((r) => r + 1), []);

    const handleAdd = async (e) => {
        e.preventDefault();
        setFormError(null);
        setSubmitting(true);
        try {
            await post("/sites", {
                ...form,
                content_selector: form.content_selector.trim() || null,
            });
            setForm({ name: "", url: "", content_selector: "" });
            reload();
        } catch (err) {
            setFormError(err.message);
        } finally {
            setSubmitting(false);
        }
    };

    const handleToggle = async (site) => {
        try {
            await patch(`/sites/${site.id}`, { is_active: !site.is_active });
            reload();
        } catch (err) {
            alert(err.message);
        }
    };

    const handleDelete = async (site) => {
        if (!confirm(`Delete "${site.name}"?`)) return;
        try {
            await del(`/sites/${site.id}`);
            reload();
        } catch (err) {
            alert(err.message);
        }
    };

    return (
        <div>
            <h2 className="section-title">News Sites</h2>

            <form className="add-form" onSubmit={handleAdd}>
                <input
                    required
                    placeholder="Site name"
                    value={form.name}
                    onChange={(e) => setForm({ ...form, name: e.target.value })}
                />
                <input
                    required
                    type="url"
                    placeholder="https://example.com"
                    value={form.url}
                    onChange={(e) => setForm({ ...form, url: e.target.value })}
                />
                <input
                    placeholder="CSS selector override (optional)"
                    title="e.g. .article-content — leave blank to use auto-detection"
                    value={form.content_selector}
                    onChange={(e) => setForm({ ...form, content_selector: e.target.value })}
                />
                <button type="submit" disabled={submitting}>
                    {submitting ? "Adding…" : "Add Site"}
                </button>
                {formError && <span className="error">{formError}</span>}
            </form>

            {loading && <p>Loading…</p>}
            {error && <p className="error">{error}</p>}

            {sites && (
                <table className="data-table">
                    <thead>
                        <tr>
                            <th>Name</th>
                            <th>URL</th>
                            <th>CSS Selector</th>
                            <th>Active</th>
                            <th>Actions</th>
                        </tr>
                    </thead>
                    <tbody>
                        {sites.map((s) => (
                            <tr key={s.id}>
                                <td>{s.name}</td>
                                <td>
                                    <a href={s.url} target="_blank" rel="noreferrer">
                                        {s.url}
                                    </a>
                                </td>
                                <td>
                                    <SelectorCell site={s} onSave={async (val) => {
                                        await patch(`/sites/${s.id}`, { content_selector: val || null });
                                        reload();
                                    }} />
                                </td>
                                <td>
                                    <button
                                        className={`toggle-btn ${s.is_active ? "active" : "inactive"}`}
                                        onClick={() => handleToggle(s)}
                                    >
                                        {s.is_active ? "Active" : "Inactive"}
                                    </button>
                                </td>
                                <td>
                                    <button className="danger-btn" onClick={() => handleDelete(s)}>
                                        Delete
                                    </button>
                                </td>
                            </tr>
                        ))}
                        {sites.length === 0 && (
                            <tr>
                                <td colSpan={5} style={{ textAlign: "center", color: "#888" }}>
                                    No sites added yet.
                                </td>
                            </tr>
                        )}
                    </tbody>
                </table>
            )}
        </div>
    );
}
