{{ config(
    materialized='incremental',
    incremental_strategy='delete+insert',
    unique_key='notice_version_key',
    on_schema_change='fail'
) }}

-- The unit of work is the landing file: when it is loaded again, all its notices are read again.
-- A notice that left its file is kept and marked as withdrawn: the next model must learn about it,
-- otherwise the failure that it created would stay forever.
with source as (
    select
        *,
        notice_id || ':' || coalesce(siren, '') as notice_version_key
    from {{ ref('stg_bodacc__notices') }}
),

files as (
    select
        source_file,
        max(loaded_at) as loaded_at
    from source
    group by source_file
),

{% if is_incremental() %}
    known_files as (
        select
            source_file,
            max(loaded_at) as loaded_at
        from {{ this }}
        group by source_file
    ),

    changed_files as (
        select
            files.source_file,
            files.loaded_at
        from files
        left join known_files on files.source_file = known_files.source_file
        where known_files.source_file is null or files.loaded_at > known_files.loaded_at
    ),
{% else %}
    changed_files as (
        select
            source_file,
            loaded_at
        from files
    ),
{% endif %}

-- The next model reads the batches that it has not seen. The number comes from the warehouse clock
-- and always increases, even when a run starts from a computer whose clock is late.
batch as (
    select
        cast(
            greatest(
                datediff(
                    'second',
                    cast('2020-01-01' as timestamp),
                    cast(current_timestamp as timestamp)
                ),
                {% if is_incremental() %}
                    (select coalesce(max(former.batch_number), 0) + 1 from {{ this }} as former)
                {% else %}
                    0
                {% endif %}
            ) as bigint
        ) as batch_number
),

current_notices as (
    select
        source.notice_version_key,
        source.notice_id,
        source.notice_type,
        source.previous_notice_id,
        source.company_key,
        source.siren,
        source.siren_issue,
        source.company_department_code,
        source.court_department_code,
        source.judgment_family,
        source.judgment_nature,
        source.judgment_text_type,
        source.judged_on,
        source.source_published_on,
        source.source_file,
        source.loaded_at,
        false as is_withdrawn
    from source
    inner join changed_files on source.source_file = changed_files.source_file
)

select
    current_notices.*,
    batch.batch_number
from current_notices
cross join batch

{% if is_incremental() %}
    union all

    select
        former.notice_version_key,
        former.notice_id,
        former.notice_type,
        former.previous_notice_id,
        former.company_key,
        former.siren,
        former.siren_issue,
        former.company_department_code,
        former.court_department_code,
        former.judgment_family,
        former.judgment_nature,
        former.judgment_text_type,
        former.judged_on,
        former.source_published_on,
        former.source_file,
        changed_files.loaded_at,
        true as is_withdrawn,
        batch.batch_number
    from {{ this }} as former
    inner join changed_files on former.source_file = changed_files.source_file
    cross join batch
    left join source on former.notice_version_key = source.notice_version_key
    where source.notice_version_key is null
{% endif %}
