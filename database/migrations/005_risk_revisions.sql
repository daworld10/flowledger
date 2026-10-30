-- Order-independent rules: a changed outcome is appended as a new revision, never edited.
alter table risk.evaluations add column revision int not null default 1;
alter table risk.evaluations drop constraint if exists evaluations_event_id_rule_id_rule_version_key;
alter table risk.evaluations add constraint evaluations_event_rule_rev_key
  unique (event_id, rule_id, rule_version, revision);
create view risk.current_evaluations as
  select distinct on (event_id, rule_id, rule_version) *
  from risk.evaluations
  order by event_id, rule_id, rule_version, revision desc;
insert into app.schema_migrations (version) values ('005_risk_revisions') on conflict do nothing;
