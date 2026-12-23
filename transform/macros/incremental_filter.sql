{# Which rows an incremental fact reads on this run.

   1. Backfill: --vars '{backfill_start: 2026-11-01, backfill_end: 2026-11-30}' reads that
      range of business dates, both ends included.
   2. Normal run: everything the loader delivered since the last run, plus an overlap.

   The watermark is load time, not event time. An event that is nine days old but landed a
   minute ago is still read; with a three-day window on updated_at it would be lost. #}
{% macro incremental_filter(loaded_at, business_date) -%}
    {%- if var('assume_incremental') or is_incremental() -%}
    {%- if var('backfill_start') and var('backfill_end') -%}
    where {{ business_date }} >= cast('{{ var("backfill_start") }}' as date)
        and {{ business_date }} <= cast('{{ var("backfill_end") }}' as date)
    {%- else -%}
    where {{ loaded_at }} >= (
        select {{ dbt.dateadd('hour', -1 * var('incremental_lookback_hours'), 'max(loaded_at)') }}
        from {{ this }}
    )
    {%- endif -%}
    {%- endif -%}
{%- endmacro %}
