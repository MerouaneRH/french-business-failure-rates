-- Runs before the copy to REPORTING, which the dashboard can read: no column of a table about to be
-- published may hold a company number.
select
    table_name,
    column_name
from information_schema.columns
where
    lower(table_name) like 'mart_%'
    and (lower(column_name) like '%siren%' or lower(column_name) like '%company_key%')
-- depends_on: {{ ref('mart_failure_rate') }}
-- depends_on: {{ ref('mart_cohort_failure') }}
-- depends_on: {{ ref('mart_bdf_reconciliation') }}
