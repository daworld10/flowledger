import { useCallback, useEffect, useState } from "react";
import { Detail, PaymentRow, Summary, getJson, usd } from "./api";

const POLL_MS = 5000;
const MAX_POLLS = 120; // bounded polling: 10 minutes, then pause

function DetailView({ id }: { id: string }) {
  const [detail, setDetail] = useState<Detail | null>(null);
  const [note, setNote] = useState<string>("Loading...");

  useEffect(() => {
    let live = true;
    setDetail(null);
    setNote("Loading...");
    getJson<Detail>(`/payments/${id}`)
      .then((r) => {
        if (!live) return;
        if (r.status === 202) setNote("Payment exists but has not been projected yet (pending).");
        else setDetail(r.body);
      })
      .catch((e) => live && setNote(`Could not load payment: ${String(e)}`));
    return () => {
      live = false;
    };
  }, [id]);

  return (
    <section className="card">
      <a href="#">&larr; Back to list</a>
      <h2>Payment {id}</h2>
      {!detail && <p>{note}</p>}
      {detail && (
        <>
          <p>
            <b>{usd(detail.payment.amount_cents)}</b> {detail.payment.currency} &middot; status{" "}
            <b>{detail.payment.status}</b>
          </p>
          <p className="muted">
            Merchant {detail.payment.merchant_id}. Created {detail.payment.payment_created_at}. Projection updated{" "}
            {detail.payment.updated_at}.
          </p>
          <h3>Event history</h3>
          <ul>
            {detail.events.map((e) => (
              <li key={e.event_id}>
                {e.event_type} &middot; event {e.event_id} &middot; received {e.received_at}
              </li>
            ))}
          </ul>
        </>
      )}
    </section>
  );
}

export default function App() {
  const [summary, setSummary] = useState<Summary | null>(null);
  const [payments, setPayments] = useState<PaymentRow[]>([]);
  const [error, setError] = useState<string | null>(null);
  const [lastOk, setLastOk] = useState<Date | null>(null);
  const [polls, setPolls] = useState(0);
  const [paused, setPaused] = useState(false);
  const [loaded, setLoaded] = useState(false);
  const [sel, setSel] = useState(window.location.hash.slice(1));

  useEffect(() => {
    const f = () => setSel(window.location.hash.slice(1));
    window.addEventListener("hashchange", f);
    return () => window.removeEventListener("hashchange", f);
  }, []);

  const refresh = useCallback(async () => {
    try {
      const [s, p] = await Promise.all([
        getJson<Summary>("/summary"),
        getJson<{ payments: PaymentRow[] }>("/payments?limit=50"),
      ]);
      if (s.body) setSummary(s.body);
      if (p.body) setPayments(p.body.payments);
      setError(null);
      setLastOk(new Date());
      setLoaded(true);
    } catch (e) {
      setError(String(e));
    }
  }, []);

  useEffect(() => {
    refresh();
  }, [refresh]);

  useEffect(() => {
    if (paused) return;
    if (polls >= MAX_POLLS) {
      setPaused(true);
      return;
    }
    const t = setTimeout(() => {
      setPolls((n) => n + 1);
      refresh();
    }, POLL_MS);
    return () => clearTimeout(t);
  }, [polls, paused, refresh]);

  return (
    <main>
      <header>
        <h1>FlowLedger</h1>
        <span className="badge">SYNTHETIC DATA &mdash; no real payments or customers</span>
      </header>

      <p className="muted">
        {lastOk ? `Last refreshed ${lastOk.toLocaleTimeString()}` : "Not loaded yet"}
        {paused ? " · auto-refresh paused " : ` · auto-refresh every ${POLL_MS / 1000}s `}
        <button
          onClick={() => {
            setPolls(0);
            setPaused(false);
            refresh();
          }}
        >
          {paused ? "Resume" : "Refresh now"}
        </button>
      </p>

      {error && <div className="error">Cannot reach the API right now: {error}. Showing the last data received.</div>}

      {sel ? (
        <DetailView id={sel} />
      ) : (
        <>
          <section className="card">
            <h2>Operational totals</h2>
            {!summary && <p>Loading...</p>}
            {summary && (
              <>
                <p>
                  <b>{summary.projected_payments}</b> payments &middot; <b>{usd(summary.projected_amount_cents)}</b>{" "}
                  {summary.currency} (payment amounts, not revenue)
                </p>
                <ul>
                  {summary.by_status.map((s) => (
                    <li key={s.status}>
                      {s.status}: {s.count} ({usd(s.amount_cents)})
                    </li>
                  ))}
                </ul>
                <p className="muted">
                  Pending: {summary.payments_not_yet_projected} payment(s) not yet projected &middot;{" "}
                  {summary.outbox_unpublished} event(s) not yet published &middot; read model last updated{" "}
                  {summary.last_projection_update ?? "never"}
                </p>
              </>
            )}
          </section>

          <section className="card">
            <h2>Payments (latest 50)</h2>
            <table>
              <thead>
                <tr>
                  <th>Payment</th>
                  <th>Amount</th>
                  <th>Status</th>
                  <th>Created (UTC)</th>
                </tr>
              </thead>
              <tbody>
                {payments.map((p) => (
                  <tr key={p.payment_id}>
                    <td>
                      <a href={`#${p.payment_id}`}>{p.payment_id.slice(0, 8)}</a>
                    </td>
                    <td>{usd(p.amount_cents)}</td>
                    <td>{p.status}</td>
                    <td>{p.payment_created_at}</td>
                  </tr>
                ))}
                {payments.length === 0 && (
                  <tr>
                    <td colSpan={4}>{loaded ? "No payments projected yet." : error ? "No data received yet." : "Loading..."}</td>
                  </tr>
                )}
              </tbody>
            </table>
          </section>
        </>
      )}
    </main>
  );
}
