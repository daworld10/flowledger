import { useCallback, useEffect, useState } from "react";
import { getJson, usd } from "./api";

const POLL_MS = 5000;
const MAX_POLLS = 120;

type TypeCount = { exception_type: string; status: string; n: number };
type ReconSummary = {
  files: number; runs: number; matched_movements: number; matched_cents: number;
  open_exceptions: number; resolved_exceptions: number; by_type: TypeCount[];
};
type RunRow = {
  id: string; status: string; started_at: string; finished_at: string | null; matched: number | null;
  missing: number | null; duplicates: number | null; amount_mismatches: number | null; unexpected: number | null;
  invalid: number | null; new_exceptions: number | null; error: string | null; merchant_id: string;
  settlement_date: string; s3_key: string; line_count: number;
};
type ExcRow = {
  id: string; exception_type: string; detail: string; expected_cents: number | null; actual_cents: number | null;
  detected_at: string; merchant_id: string; settlement_date: string; status: string;
};
type HistoryRow = { id: number; event_type: string; actor: string; note: string | null; created_at: string };
type ExcDetail = { exception: ExcRow & { s3_key: string }; history: HistoryRow[] };

function usePolled<T>(path: string) {
  const [data, setData] = useState<T | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [lastOk, setLastOk] = useState<Date | null>(null);
  const [loaded, setLoaded] = useState(false);
  const [stopped, setStopped] = useState(false);
  const load = useCallback(async () => {
    try {
      const r = await getJson<T>(path);
      setData(r.body);
      setError(null);
      setLastOk(new Date());
    } catch (e) {
      setError(e instanceof Error ? e.message : String(e));
    } finally {
      setLoaded(true);
    }
  }, [path]);
  useEffect(() => {
    setLoaded(false);
    setStopped(false);
    void load();
    let n = 0;
    const t = setInterval(() => {
      n += 1;
      if (n >= MAX_POLLS) { clearInterval(t); setStopped(true); return; }
      void load();
    }, POLL_MS);
    return () => clearInterval(t);
  }, [load]);
  return { data, error, lastOk, loaded, stopped, reload: load };
}

function Status(p: { error: string | null; lastOk: Date | null; stopped: boolean; reload: () => void }) {
  return (
    <p>
      <strong>Synthetic data only.</strong>{" "}
      {p.lastOk ? `Last refreshed ${p.lastOk.toLocaleTimeString()}.` : "Not refreshed yet."}{" "}
      {p.stopped ? "Auto-refresh stopped after 120 polls. " : "Refreshes every 5 s. "}
      <button onClick={p.reload}>Refresh now</button>
      {p.error && <span role="alert" style={{ color: "#b00020", marginLeft: 8 }}>Could not refresh: {p.error}</span>}
    </p>
  );
}

const cents = (v: number | null) => (v === null ? "—" : usd(v));
const short = (s: string) => s.slice(0, 8);

function RunsPage() {
  const sum = usePolled<ReconSummary>("/recon/summary");
  const runs = usePolled<{ runs: RunRow[] }>("/recon/runs?limit=50");
  const s = sum.data;
  return (
    <section>
      <h2>Settlement reconciliation</h2>
      <Status error={sum.error ?? runs.error} lastOk={sum.lastOk} stopped={sum.stopped} reload={() => { void sum.reload(); void runs.reload(); }} />
      {!sum.loaded && <p>Loading…</p>}
      {s && (
        <ul>
          <li>Settlement files: {s.files}</li>
          <li>Reconciliation runs (every attempt, including reprocessing): {s.runs}</li>
          <li>Matched movements: {s.matched_movements} ({usd(s.matched_cents)} of ledger amounts)</li>
          <li>Open exceptions: {s.open_exceptions} · Resolved: {s.resolved_exceptions} — <a href="#exceptions">view exceptions</a></li>
        </ul>
      )}
      <h3>Runs</h3>
      {runs.loaded && (runs.data?.runs.length ?? 0) === 0 && <p>No reconciliation runs recorded yet.</p>}
      {runs.data && runs.data.runs.length > 0 && (
        <table>
          <thead><tr><th>Started (UTC)</th><th>Merchant</th><th>Day</th><th>Status</th><th>Matched</th><th>Missing</th><th>Duplicate</th><th>Amount diff</th><th>Unexpected</th><th>Invalid</th><th>New exc.</th></tr></thead>
          <tbody>
            {runs.data.runs.map((r) => (
              <tr key={r.id} title={r.error ?? r.s3_key}>
                <td>{r.started_at.slice(0, 19).replace("T", " ")}</td><td>{short(r.merchant_id)}</td><td>{r.settlement_date}</td>
                <td>{r.status}</td><td>{r.matched ?? "—"}</td><td>{r.missing ?? "—"}</td><td>{r.duplicates ?? "—"}</td>
                <td>{r.amount_mismatches ?? "—"}</td><td>{r.unexpected ?? "—"}</td><td>{r.invalid ?? "—"}</td><td>{r.new_exceptions ?? "—"}</td>
              </tr>
            ))}
          </tbody>
        </table>
      )}
      <p><small>Reprocessing a file adds a run but no new exceptions. Amounts are synthetic USD.</small></p>
    </section>
  );
}

function ExceptionsPage() {
  const [filter, setFilter] = useState("open");
  const [sel, setSel] = useState<string | null>(null);
  const [detail, setDetail] = useState<ExcDetail | null>(null);
  const [detailErr, setDetailErr] = useState<string | null>(null);
  const [bump, setBump] = useState(0);
  const [note, setNote] = useState("");
  const [busy, setBusy] = useState(false);
  const [msg, setMsg] = useState<string | null>(null);
  const list = usePolled<{ exceptions: ExcRow[] }>(`/recon/exceptions?status=${filter}`);

  useEffect(() => {
    if (!sel) { setDetail(null); return; }
    let live = true;
    getJson<ExcDetail>(`/recon/exceptions/${sel}`)
      .then((r) => { if (live) { setDetail(r.body); setDetailErr(null); } })
      .catch((e) => { if (live) setDetailErr(e instanceof Error ? e.message : String(e)); });
    return () => { live = false; };
  }, [sel, bump]);

  async function submit() {
    if (!sel) return;
    setBusy(true);
    setMsg(null);
    try {
      const res = await fetch(`/api/recon/exceptions/${sel}/resolve`, {
        method: "POST", headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ note }), signal: AbortSignal.timeout(4000),
      });
      if (!res.ok) {
        setMsg(`Resolve failed (HTTP ${res.status}): ${(await res.text()).slice(0, 200)}`);
      } else {
        setNote("");
        setMsg("Resolved. The original discrepancy is preserved and an audit event was appended.");
        setBump((b) => b + 1);
        void list.reload();
      }
    } catch (e) {
      setMsg(`Resolve failed: ${e instanceof Error ? e.message : String(e)}`);
    } finally {
      setBusy(false);
    }
  }

  const rows = list.data?.exceptions ?? [];
  return (
    <section>
      <h2>Reconciliation exceptions</h2>
      <Status error={list.error} lastOk={list.lastOk} stopped={list.stopped} reload={() => void list.reload()} />
      <label>Show: <select value={filter} onChange={(e) => setFilter(e.target.value)}>
        <option value="open">open</option><option value="resolved">resolved</option><option value="all">all</option>
      </select></label>
      {!list.loaded && <p>Loading…</p>}
      {list.loaded && !list.error && rows.length === 0 && <p>No {filter === "all" ? "" : filter} exceptions.</p>}
      {rows.length > 0 && (
        <table>
          <thead><tr><th>Detected (UTC)</th><th>Type</th><th>Status</th><th>Expected</th><th>Actual</th><th>Detail</th><th></th></tr></thead>
          <tbody>
            {rows.map((r) => (
              <tr key={r.id}>
                <td>{r.detected_at.slice(0, 19).replace("T", " ")}</td><td>{r.exception_type}</td><td>{r.status}</td>
                <td>{cents(r.expected_cents)}</td><td>{cents(r.actual_cents)}</td><td>{r.detail}</td>
                <td><button onClick={() => { setSel(r.id); setMsg(null); }}>Open</button></td>
              </tr>
            ))}
          </tbody>
        </table>
      )}
      {sel && (
        <div style={{ border: "1px solid #999", padding: 12, marginTop: 16 }}>
          <h3>Exception {short(sel)}</h3>
          {detailErr && <p role="alert" style={{ color: "#b00020" }}>Could not load detail: {detailErr}</p>}
          {!detail && !detailErr && <p>Loading…</p>}
          {detail && (
            <>
              <p>{detail.exception.exception_type} · status <strong>{detail.exception.status}</strong> · expected {cents(detail.exception.expected_cents)} · actual {cents(detail.exception.actual_cents)}</p>
              <p>{detail.exception.detail}</p>
              <h4>Audit history (append-only)</h4>
              <ol>
                {detail.history.map((h) => (
                  <li key={h.id}>{h.created_at.slice(0, 19).replace("T", " ")} — {h.event_type} by {h.actor}{h.note ? `: ${h.note}` : ""}</li>
                ))}
              </ol>
              {detail.exception.status === "OPEN" && (
                <div>
                  <label>Resolution note (required, min 3 chars):<br />
                    <textarea rows={2} cols={60} maxLength={500} value={note} onChange={(e) => setNote(e.target.value)} />
                  </label><br />
                  <button disabled={busy || note.trim().length < 3} onClick={() => void submit()}>{busy ? "Saving…" : "Mark resolved"}</button>
                </div>
              )}
            </>
          )}
          {msg && <p role="status">{msg}</p>}
          <button onClick={() => setSel(null)}>Close</button>
        </div>
      )}
    </section>
  );
}

export function ReconView(props: { page: "recon" | "exceptions" }) {
  return props.page === "exceptions" ? <ExceptionsPage /> : <RunsPage />;
}
