BEGIN;
CREATE SCHEMA IF NOT EXISTS app;
CREATE TABLE IF NOT EXISTS app.schema_migrations (
  version text PRIMARY KEY, applied_at timestamptz NOT NULL DEFAULT now());

CREATE TABLE app.merchants (
  id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
  name text NOT NULL,
  created_at timestamptz NOT NULL DEFAULT now());

CREATE TABLE app.payments (
  id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
  merchant_id uuid NOT NULL REFERENCES app.merchants(id),
  amount_cents bigint NOT NULL CHECK (amount_cents > 0),
  currency char(3) NOT NULL DEFAULT 'USD' CHECK (currency = 'USD'),
  status text NOT NULL CHECK (status IN ('PENDING','AUTHORIZED','CAPTURED','FAILED','CANCELLED')),
  created_at timestamptz NOT NULL DEFAULT now(),
  updated_at timestamptz NOT NULL DEFAULT now());

CREATE TABLE app.payment_attempts (
  id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
  payment_id uuid NOT NULL REFERENCES app.payments(id),
  attempt_number int NOT NULL CHECK (attempt_number > 0),
  status text NOT NULL CHECK (status IN ('STARTED','SUCCEEDED','FAILED')),
  failure_reason text,
  created_at timestamptz NOT NULL DEFAULT now(),
  UNIQUE (payment_id, attempt_number));

CREATE TABLE app.refunds (
  id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
  payment_id uuid NOT NULL REFERENCES app.payments(id),
  amount_cents bigint NOT NULL CHECK (amount_cents > 0),
  status text NOT NULL CHECK (status IN ('PENDING','COMPLETED','FAILED')),
  created_at timestamptz NOT NULL DEFAULT now());

CREATE TABLE app.idempotency_keys (
  merchant_id uuid NOT NULL REFERENCES app.merchants(id),
  idempotency_key text NOT NULL,
  request_hash text NOT NULL,
  payment_id uuid REFERENCES app.payments(id),
  created_at timestamptz NOT NULL DEFAULT now(),
  PRIMARY KEY (merchant_id, idempotency_key));

CREATE TABLE app.outbox_events (
  id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
  aggregate_id uuid NOT NULL,
  event_type text NOT NULL,
  payload jsonb NOT NULL,
  created_at timestamptz NOT NULL DEFAULT now(),
  published_at timestamptz);
CREATE INDEX outbox_unpublished_idx ON app.outbox_events (created_at) WHERE published_at IS NULL;

INSERT INTO app.schema_migrations (version) VALUES ('001_init');
COMMIT;
