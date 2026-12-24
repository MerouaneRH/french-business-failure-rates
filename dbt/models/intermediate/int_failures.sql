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

progress as (
    select max(processed_at) as notices_processed_at from {{ ref('int_bodacc__notices') }}
),

{% if is_incremental() %}
    changed_notices as (
        select
            notice_id,
            previous_notice_id,
            company_key
        from {{ ref('int_bodacc__notices') }}
        where processed_at > (
            select coalesce(max(former.notices_processed_at), cast('1900-01-01' as timestamp))
            from {{ this }} as former
        )
    ),

    touched_companies as (
        select company_key from changed_notices
        union distinct
        -- a correction or a cancellation touches the company of the original notice
        select original.company_key
        from {{ ref('int_bodacc__notices') }} as original
        inner join changed_notices on original.notice_id = changed_notices.previous_notice_id
        union distinct
        -- and an original published again touches the company named by its correction
        select correction.company_key
        from {{ ref('int_bodacc__notices') }} as correction
        inner join changed_notices on correction.previous_notice_id = changed_notices.notice_id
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
    progress.notices_processed_at
from result
cross join progress
