import { useCallback, useEffect, useState } from "react";
import { getJson, usd } from "./api";

type Meta = { built_at_utc: string | null; note: string };
type MoneyRow = { day: string; merchant_id: string; merchant_name: string | null; captured_amount_cents: number; refunded_amount_cents: number; net_captured_amount_cents: number };
type AttemptRow = { day: string; merchant_name: string | null; succeeded_attempts: number; failed_attempts: number; finished_attempts: number; attempt_success_rate: number | null };
type RiskRow = { day: string; rule_id: string; evaluations: number; flag_count: number; flagged_payments: number };
type ReconRow = { day: string; merchant_name: string | null; expected_movements: number; matched_movements: number; reconciliation_match_rate: number | null; avg_settlement_delay_seconds: number | null; max_settlement_delay_seconds: number | null };
type ExcRow = { exception_type: string; open_exceptions: number; resolved_exceptions: number; total_exceptions: number };
type Data = { meta: Meta; money: MoneyRow[]; attempts: AttemptRow[]; risk: RiskRow[]; recon: ReconRow[]; exc: ExcRow[] };

const pct = (r: number | null) => (r === null ? "n/a" : `${(r * 100).toFixed(1)}%`);
const name = (n: string | null) => n ?? "(unknown merchant)";

function Bar(p: { value: number; max: number; label: string }) {
  const w = p.max > 0 ? Math.max(0, Math.min(100, (p.value / p.max) * 100)) : 0;
  return (
    <div style={{ display: "flex", alignItems: "center", gap: 8 }}>
      <div aria-hidden style={{ flex: 1, minWidth: 80, background: "#e5e5e5", height: 12 }}>
        <div style={{ width: `${w}%`, background: "#2b6cb0", height: 12 }} />
      </div>
      <span style={{ minWidth: 80, textAlign: "right" }}>{p.label}</span>
    </div>
  );
}

export function ReportsView() {
  const [data, setData] = useState<Data | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [loaded, setLoaded] = useState(false);

  const load = useCallback(async () => {
    try {
      const [meta, money, attempts, risk, recon, exc] = await Promise.all([
        getJson<Meta>("/reports/meta"),
        getJson<{ rows: MoneyRow[] }>("/reports/money"),
        getJson<{ rows: AttemptRow[] }>("/reports/attempts"),
        getJson<{ rows: RiskRow[] }>("/reports/risk"),
        getJson<{ rows: ReconRow[] }>("/reports/reconciliation"),
        getJson<{ rows: ExcRow[] }>("/reports/open-exceptions"),
      ]);
      if (!meta.body || !money.body || !attempts.body || !risk.body || !recon.body || !exc.body) throw new Error("incomplete response");
      setData({ meta: meta.body, money: money.body.rows, attempts: attempts.body.rows, risk: risk.body.rows, recon: recon.body.rows, exc: exc.body.rows });
      setError(null);
    } catch (e) {
      setError(e instanceof Error ? e.message : String(e));
    } finally {
      setLoaded(true);
    }
  }, []);
  useEffect(() => { void load(); }, [load]);

  const maxCap = Math.max(0, ...(data?.money.map((m) => m.captured_amount_cents) ?? []));
  const maxFlag = Math.max(0, ...(data?.risk.map((r) => r.flag_count) ?? []));
  return (
    <section>
      <h2>Historical reports</h2>
      <p>
        <strong>Synthetic data only.</strong>{" "}
        {data?.meta.built_at_utc ? `Reporting tables last built ${data.meta.built_at_utc.slice(0, 19).replace("T", " ")} UTC (rebuilt on demand with dbt; may lag live data).` : "Reporting tables not loaded."}{" "}
        <button onClick={() => void load()}>Reload</button>
      </p>
      {error && (
        <p role="alert" style={{ color: "#b00020" }}>
          Could not load reports: {error}. A 503 means the dbt reporting tables have not been built yet.
        </p>
      )}
      {!loaded && <p>Loading…</p>}
      {data && (
        <>
          <h3>Payment volume (USD, by UTC day and merchant)</h3>
          <p><small>Payment amounts, not recognized revenue. Net = captured − refunded, refunds counted on the refund day.</small></p>
          <table>
            <thead><tr><th>Day</th><th>Merchant</th><th>Captured</th><th style={{ width: "30%" }}>Captured (bar)</th><th>Refunded</th><th>Net</th></tr></thead>
            <tbody>
              {data.money.map((m) => (
                <tr key={m.day + m.merchant_id}>
                  <td>{m.day}</td><td>{name(m.merchant_name)}</td><td>{usd(m.captured_amount_cents)}</td>
                  <td><Bar value={m.captured_amount_cents} max={maxCap} label="" /></td>
                  <td>{usd(m.refunded_amount_cents)}</td><td>{usd(m.net_captured_amount_cents)}</td>
                </tr>
              ))}
            </tbody>
          </table>

          <h3>Payment attempt success rate</h3>
          <p><small>Finished attempts only (succeeded ÷ succeeded + failed); unfinished attempts excluded.</small></p>
          <table>
            <thead><tr><th>Day</th><th>Merchant</th><th>Succeeded</th><th>Failed</th><th>Rate</th></tr></thead>
            <tbody>
              {data.attempts.map((a) => (
                <tr key={a.day + name(a.merchant_name)}><td>{a.day}</td><td>{name(a.merchant_name)}</td><td>{a.succeeded_attempts}</td><td>{a.failed_attempts}</td><td>{pct(a.attempt_success_rate)}</td></tr>
              ))}
            </tbody>
          </table>

          <h3>Advisory risk flags by rule</h3>
          <p><small>Advisory flags from explainable rules. They are not proof of fraud.</small></p>
          <table>
            <thead><tr><th>Day</th><th>Rule</th><th>Evaluations</th><th style={{ width: "30%" }}>Flags</th><th>Flagged payments</th></tr></thead>
            <tbody>
              {data.risk.map((r) => (
                <tr key={r.day + r.rule_id}>
                  <td>{r.day}</td><td>{r.rule_id}</td><td>{r.evaluations}</td>
                  <td><Bar value={r.flag_count} max={maxFlag} label={String(r.flag_count)} /></td><td>{r.flagged_payments}</td>
                </tr>
              ))}
            </tbody>
          </table>

          <h3>Settlement reconciliation</h3>
          <p><small>Only merchant-days that have an ingested settlement file. Delay = time from the movement until the matching file was ingested (synthetic, not a bank delay).</small></p>
          <table>
            <thead><tr><th>Day</th><th>Merchant</th><th>Matched / expected</th><th>Match rate</th><th>Avg delay</th><th>Max delay</th></tr></thead>
            <tbody>
              {data.recon.map((r) => (
                <tr key={r.day + name(r.merchant_name)}>
                  <td>{r.day}</td><td>{name(r.merchant_name)}</td><td>{r.matched_movements} / {r.expected_movements}</td><td>{pct(r.reconciliation_match_rate)}</td>
                  <td>{r.avg_settlement_delay_seconds === null ? "—" : `${r.avg_settlement_delay_seconds}s`}</td>
                  <td>{r.max_settlement_delay_seconds === null ? "—" : `${r.max_settlement_delay_seconds}s`}</td>
                </tr>
              ))}
            </tbody>
          </table>

          <h3>Exceptions (snapshot when dbt last ran)</h3>
          <table>
            <thead><tr><th>Type</th><th>Open</th><th>Resolved</th><th>Total</th></tr></thead>
            <tbody>
              {data.exc.map((e) => (<tr key={e.exception_type}><td>{e.exception_type}</td><td>{e.open_exceptions}</td><td>{e.resolved_exceptions}</td><td>{e.total_exceptions}</td></tr>))}
            </tbody>
          </table>
        </>
      )}
    </section>
  );
}
