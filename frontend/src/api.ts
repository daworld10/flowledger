export type PaymentRow = {
  payment_id: string;
  merchant_id: string;
  amount_cents: number;
  currency: string;
  status: string;
  payment_created_at: string;
  updated_at: string;
};

export type Summary = {
  currency: string;
  projected_payments: number;
  projected_amount_cents: number;
  by_status: { status: string; count: number; amount_cents: number }[];
  last_projection_update: string | null;
  payments_not_yet_projected: number;
  outbox_unpublished: number;
};

export type EventRow = {
  event_id: string;
  event_type: string;
  event_created_at: string | null;
  received_at: string | null;
};

export type Detail = { payment: PaymentRow; events: EventRow[] };

// All data comes through FastAPI (/api is proxied by nginx). No credentials here.
export async function getJson<T>(path: string): Promise<{ status: number; body: T | null }> {
  const res = await fetch(`/api${path}`, { signal: AbortSignal.timeout(4000) });
  if (res.status === 202) return { status: 202, body: null };
  if (!res.ok) throw new Error(`HTTP ${res.status} for ${path}`);
  return { status: res.status, body: (await res.json()) as T };
}

export function usd(cents: number): string {
  return "$" + (cents / 100).toLocaleString("en-US", { minimumFractionDigits: 2, maximumFractionDigits: 2 });
}

export type RiskRule = { rule_id: string; rule_version: number; evaluated: number; flags: number };
export type RiskSummary = {
  rules: RiskRule[];
  last_evaluation: string | null;
  payments_not_yet_risk_evaluated: number;
};
export type RiskFlag = {
  event_id: string;
  payment_id: string;
  rule_id: string;
  rule_version: number;
  revision: number;
  reason: string;
  evaluated_at: string;
  amount_cents: number | null;
  merchant_id: string | null;
};
export type RiskEval = {
  rule_id: string;
  rule_version: number;
  outcome: string;
  reason: string;
  revision: number;
  evaluated_at: string;
};
