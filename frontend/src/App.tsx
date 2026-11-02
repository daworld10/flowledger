import { useCallback, useEffect, useState } from "react";
import { ReconView } from "./Recon";
import { ReportsView } from "./Reports";
import { Detail, PaymentRow, RiskEval, RiskFlag, RiskSummary, Summary, getJson, usd } from "./api";

const POLL_MS = 5000;
const MAX_POLLS = 120; // bounded polling: 10 minutes, then pause

const ADVISORY = "Advisory signals from simple, versioned rules. Not proof of fraud.";

function PaymentRisk({ id }: { id: string }) {
  const [rows, setRows] = useState<RiskEval[] | null>(null);
  const [note, setNote] = useState("Loading risk results...");
  useEffect(() => {
    let live = true;
    getJson<{ evaluations: RiskEval[] }>(`/risk/payments/${id}`)
      .then((r) => {
        if (!live || !r.body) return;
        if (r.body.evaluations.length === 0) setNote("Not risk-evaluated yet (pending).");
        else setRows(r.body.evaluations);
      })
      .catch((e) => live && setNote(`Could not load risk results: ${String(e)}`));
    return () => {
      live = false;
    };
  }, [id]);
  return (
    <>
      <h3>Risk evaluation</h3>
      <p className="muted">{ADVISORY}</p>
      {!rows && <p>{note}</p>}
      {rows && (
        <ul>
          {rows.map((r) => (
            <li key={r.rule_id}>
              <b>{r.outcome}</b> &middot; {r.rule_id} v{r.rule_version} (revision {r.revision}) &middot; {r.reason}
            </li>
          ))}
        </ul>
      )}
    </>
  );
}

function RiskView() {
  const [summary, setSummary] = useState<RiskSummary | null>(null);
  const [flags, setFlags] = useState<RiskFlag[]>([]);
  const [error, setError] = useState<string | null>(null);
  const [loaded, setLoaded] = useState(false);
  const [at, setAt] = useState<Date | null>(null);

  const load = useCallback(async () => {
    try {
      const [s, f] = await Promise.all([
        getJson<RiskSummary>("/risk/summary"),
        getJson<{ flags: RiskFlag[] }>("/risk/flags?limit=50"),
      ]);
      if (s.body) setSummary(s.body);
      if (f.body) setFlags(f.body.flags);
      setError(null);
      setLoaded(true);
      setAt(new Date());
    } catch (e) {
      setError(String(e));
    }
  }, []);

  useEffect(() => {
    load();
    let n = 0;
    const t = setInterval(() => {
      n += 1;
      if (n > MAX_POLLS) {
        clearInterval(t);
        return;
      }
      load();
    }, POLL_MS);
    return () => clearInterval(t);
  }, [load]);

  return (
    <>
      <section className="card">
        <h2>Risk flags (advisory)</h2>
        <p className="muted">
          {ADVISORY} {at ? `Last refreshed ${at.toLocaleTimeString()}.` : "Not loaded yet."}{" "}
          <button onClick={load}>Refresh now</button>
        </p>
        {error && <div className="error">Cannot reach the API right now: {error}. Showing the last data received.</div>}
        {summary && (
          <>
            <ul>
              {summary.rules.map((r) => (
                <li key={`${r.rule_id}-${r.rule_version}`}>
                  {r.rule_id} v{r.rule_version}: {r.flags} flag(s) of {r.evaluated} evaluated
                </li>
              ))}
            </ul>
            <p className="muted">
              Pending: {summary.payments_not_yet_risk_evaluated} payment(s) not yet risk-evaluated &middot; last
              evaluation {summary.last_evaluation ?? "never"}. A flag can appear after the payment itself when a related
              event arrives later.
            </p>
          </>
        )}
      </section>
      <section className="card">
        <h2>Current flags (latest 50)</h2>
        <table>
          <thead>
            <tr>
              <th>Payment</th>
              <th>Amount</th>
              <th>Rule</th>
              <th>Why</th>
              <th>Evaluated (UTC)</th>
            </tr>
          </thead>
          <tbody>
            {flags.map((f) => (
              <tr key={`${f.event_id}-${f.rule_id}`}>
                <td>
                  <a href={`#${f.payment_id}`}>{f.payment_id.slice(0, 8)}</a>
                </td>
                <td>{f.amount_cents === null ? "?" : usd(f.amount_cents)}</td>
                <td>
                  {f.rule_id} v{f.rule_version} (rev {f.revision})
                </td>
                <td>{f.reason}</td>
                <td>{f.evaluated_at}</td>
              </tr>
            ))}
            {flags.length === 0 && (
              <tr>
                <td colSpan={5}>{loaded ? "No flags." : error ? "No data received yet." : "Loading..."}</td>
              </tr>
            )}
          </tbody>
        </table>
      </section>
    </>
  );
}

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
          <PaymentRisk id={id} />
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
        <nav>
          <a href="#">Payments</a> &middot; <a href="#risk">Risk flags</a> &middot; <a href="#recon">Reconciliation</a> &middot; <a href="#exceptions">Exceptions</a> &middot; <a href="#reports">Reports</a>
        </nav>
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

      {sel === "reports" ? (
        <ReportsView />
      ) : sel === "recon" || sel === "exceptions" ? (
        <ReconView page={sel as "recon" | "exceptions"} />
      ) : sel === "risk" ? (
        <RiskView />
      ) : sel ? (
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
