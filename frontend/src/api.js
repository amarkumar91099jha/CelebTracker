import { useState, useEffect } from "react";

const API = "";  // same-origin when served by FastAPI

export function useFetch(path, deps = []) {
    const [data, setData] = useState(null);
    const [loading, setLoading] = useState(true);
    const [error, setError] = useState(null);

    useEffect(() => {
        setLoading(true);
        setError(null);
        fetch(`${API}${path}`)
            .then((r) => {
                if (!r.ok) throw new Error(`${r.status} ${r.statusText}`);
                return r.json();
            })
            .then((d) => { setData(d); setLoading(false); })
            .catch((e) => { setError(e.message); setLoading(false); });
        // eslint-disable-next-line react-hooks/exhaustive-deps
    }, deps);

    return { data, loading, error };
}

export async function post(path, body) {
    const r = await fetch(`${API}${path}`, {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: body ? JSON.stringify(body) : undefined,
    });
    if (!r.ok) {
        const detail = await r.json().catch(() => ({}));
        throw new Error(detail?.detail ?? `${r.status} ${r.statusText}`);
    }
    return r.json();
}

export async function del(path) {
    const r = await fetch(`${API}${path}`, { method: "DELETE" });
    if (!r.ok && r.status !== 204) throw new Error(`${r.status} ${r.statusText}`);
}

export async function patch(path, body) {
    const r = await fetch(`${API}${path}`, {
        method: "PATCH",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify(body),
    });
    if (!r.ok) {
        const detail = await r.json().catch(() => ({}));
        throw new Error(detail?.detail ?? `${r.status} ${r.statusText}`);
    }
    return r.json();
}
