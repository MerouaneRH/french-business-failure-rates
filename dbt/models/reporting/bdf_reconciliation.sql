-- depends_on: {{ ref('mart_failure_rate') }}
-- depends_on: {{ ref('mart_cohort_failure') }}
-- depends_on: {{ ref('mart_bdf_reconciliation') }}
select * from {{ ref('mart_bdf_reconciliation') }}
