{#- SAP exports dates as YYYYMMDD text; empty or '00000000' means "no date". -#}
{% macro parse_sap_date(column) -%}
    case when {{ column }} is null or {{ column }} in ('', '00000000') then null
         else try_to_date({{ column }}, 'YYYYMMDD') end
{%- endmacro %}

{#- German number format: '.' thousands separator, ',' decimal separator (1.234,50). -#}
{% macro parse_german_decimal(column, scale=2) -%}
    try_to_decimal(replace(replace({{ column }}, '.', ''), ',', '.'), 18, {{ scale }})
{%- endmacro %}
