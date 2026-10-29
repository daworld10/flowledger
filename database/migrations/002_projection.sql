BEGIN;
CREATE SCHEMA IF NOT EXISTS projection;
CREATE TABLE projection.processed_events (
  consumer_name text NOT NULL, event_id uuid NOT NULL,
  kafka_partition int NOT NULL, kafka_offset bigint NOT NULL,
  processed_at timestamptz NOT NULL DEFAULT now(),
  PRIMARY KEY (consumer_name, event_id));
CREATE TABLE projection.event_history (
  event_id uuid PRIMARY KEY, event_type text NOT NULL, aggregate_id uuid NOT NULL,
  payload jsonb NOT NULL, event_created_at timestamptz NOT NULL,
  kafka_partition int NOT NULL, kafka_offset bigint NOT NULL,
  received_at timestamptz NOT NULL DEFAULT now());
CREATE FUNCTION projection.forbid_change() RETURNS trigger LANGUAGE plpgsql AS $$
BEGIN RAISE EXCEPTION 'event_history is append-only'; END $$;
CREATE TRIGGER event_history_immutable BEFORE UPDATE OR DELETE ON projection.event_history
  FOR EACH ROW EXECUTE FUNCTION projection.forbid_change();
CREATE TABLE projection.payment_read_model (
  payment_id uuid PRIMARY KEY, merchant_id uuid NOT NULL, amount_cents bigint NOT NULL,
  currency char(3) NOT NULL, status text NOT NULL, payment_created_at timestamptz NOT NULL,
  last_event_id uuid NOT NULL, updated_at timestamptz NOT NULL DEFAULT now());
CREATE TABLE projection.dead_letters (
  id bigserial PRIMARY KEY, consumer_name text NOT NULL, kafka_partition int, kafka_offset bigint,
  raw_value text, error text NOT NULL, received_at timestamptz NOT NULL DEFAULT now(),
  UNIQUE (consumer_name, kafka_partition, kafka_offset));
CREATE FUNCTION projection.rebuild_payment_read_model() RETURNS bigint LANGUAGE plpgsql AS $$
DECLARE n bigint;
BEGIN
  DELETE FROM projection.payment_read_model;
  INSERT INTO projection.payment_read_model
    (payment_id, merchant_id, amount_cents, currency, status, payment_created_at, last_event_id)
  SELECT (payload->>'id')::uuid, (payload->>'merchant_id')::uuid, (payload->>'amount_cents')::bigint,
         payload->>'currency', payload->>'status', (payload->>'created_at')::timestamptz, event_id
  FROM projection.event_history WHERE event_type = 'payment.created';
  GET DIAGNOSTICS n = ROW_COUNT;
  RETURN n;
END $$;
INSERT INTO app.schema_migrations (version) VALUES ('002_projection');
COMMIT;
