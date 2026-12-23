{# Which rows an incremental fact reads on this run.

   1. Every run: everything the loader delivered since the last run, plus an overlap.
   2. Backfill: --vars '{backfill_start: 2026-11-01, backfill_end: 2026-11-30}' also reads
      that range of business dates, both ends included.

   A backfill must include part 1. It writes rows with a new load time, which moves the
   watermark, and a later run would then skip deliveries that nobody has read yet.

   The watermark is load time, not event time. An event that is nine days old but landed a
   minute ago is still read; with a three-day window on updated_at it would be lost. #}
{% macro incremental_filter(loaded_at, business_date) -%}
    {%- set first_day = var('backfill_start') -%}
    {%- set last_day = var('backfill_end') -%}
    {%- if (first_day and not last_day) or (last_day and not first_day) -%}
        {{ exceptions.raise_compiler_error('A backfill needs both backfill_start and backfill_end.') }}
    {%- endif -%}
    {%- if var('assume_incremental') or is_incremental() -%}
    {#- An empty table has no newest row. Without the coalesce it would stay empty for good. #}
    where {{ loaded_at }} >= (
        select {{ dbt.dateadd('hour', -1 * var('incremental_lookback_hours'), "coalesce(max(loaded_at), cast('1900-01-01' as " ~ dbt.type_timestamp() ~ "))") }}
        from {{ this }}
    )
    {%- if first_day and last_day %}
        or (
            {{ business_date }} >= cast('{{ first_day }}' as date)
            and {{ business_date }} <= cast('{{ last_day }}' as date)
        )
    {%- endif -%}
    {%- endif -%}
{%- endmacro %}
