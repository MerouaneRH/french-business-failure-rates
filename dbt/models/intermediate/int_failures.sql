{{ config(
    materialized='incremental',
    incremental_strategy='delete+insert',
    unique_key='company_key',
    on_schema_change='fail'
) }}

-- One row per company and failure. One failure can span many judgments, so a new judgment can
-- change the past ones: every failure of a touched company is computed again.
with judgments as (
    select * from {{ ref('int_bodacc__judgments') }}
    where date_issue is null
),

linked_notices as (
    select
        original_id,
        company_key,
        batch_number
    from {{ ref('int_bodacc__linked_notices') }}
),

progress as (
    select max(batch_number) as last_batch_number from linked_notices
),

{% if is_incremental() %}
    -- A notice can change the failure of a company that it does not name: the one of the original,
    -- or the one named by an earlier correction. The whole chain is therefore touched.
    changed_chains as (
        select distinct linked_notices.original_id
        from linked_notices
        where linked_notices.batch_number > (
            select coalesce(max(former.last_batch_number), 0) from {{ this }} as former
        )
    ),

    touched_companies as (
        select linked_notices.company_key
        from linked_notices
        inner join changed_chains on linked_notices.original_id = changed_chains.original_id
        union distinct
        -- companies that no notice names any more, after a full refresh of the notices alone
        select former.company_key
        from {{ this }} as former
        left join linked_notices on former.company_key = linked_notices.company_key
        where linked_notices.company_key is null
    ),
{% endif %}

ordered as (
    select
        *,
        -- On the same day, an end comes before a new start.
        lag(judgment_role) over (
            partition by company_key
            order by
                judged_on,
                case judgment_role when 'end' then 0 when 'restart' then 1 else 2 end,
                notice_id
        ) as previous_role
    from judgments
    {% if is_incremental() %}
        where company_key in (select touched_companies.company_key from touched_companies)
    {% endif %}
),

-- A start only counts when no procedure is open: a liquidation after a redressement is the same
-- failure. Without a SIREN nothing can be linked, so an unclear start is not counted.
failures as (
    select
        *,
        row_number() over (partition by company_key order by judged_on, notice_id) as failure_number
    from ordered
    where
        judgment_role != 'end'
        and (siren is not null or judgment_role != 'unclear_start')
        and (
            previous_role is null
            or previous_role = 'end'
            or (judgment_role = 'restart' and previous_role != 'restart')
        )
),

result as (
    select
        failures.company_key,
        cast(failures.failure_number as integer) as failure_number,
        failures.notice_id,
        failures.siren,
        failures.department_code,
        failures.department_source,
        failures.judged_on,
        failures.published_on,
        failures.judgment_role,
        failures.procedure_type
    from failures

    {% if is_incremental() %}
        union all

        -- Number 0 means "no failure any more". Without this row, delete+insert would not see the
        -- company and would keep a failure whose notice was cancelled.
        select
            touched_companies.company_key,
            0 as failure_number,
            null as notice_id,
            null as siren,
            null as department_code,
            null as department_source,
            null as judged_on,
            null as published_on,
            null as judgment_role,
            null as procedure_type
        from touched_companies
        left join failures on touched_companies.company_key = failures.company_key
        where failures.company_key is null
    {% endif %}
)

select
    result.*,
    progress.last_batch_number
from result
cross join progress
