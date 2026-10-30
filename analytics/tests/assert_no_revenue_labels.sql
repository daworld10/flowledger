-- Payment amounts must never be labelled as revenue in the reporting schema.
select table_name, column_name from information_schema.columns
where table_schema = 'reporting' and (column_name ilike '%revenue%' or table_name ilike '%revenue%')
