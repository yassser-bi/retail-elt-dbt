{{
    config(
        materialized='incremental',
        unique_key='order_line_id',
        incremental_strategy='merge',
        on_schema_change='append_new_columns'
    )
}}

-- Incremental MERGE on order_line_id: a changed or resent record updates its row
-- instead of adding a new one, so no order line is ever counted twice.
select
    order_line_id,
    channel,
    order_id,
    order_date,
    customer_id,
    product_id,
    quantity,
    net_amount,
    currency,
    _source_file,
    _loaded_at,
    current_timestamp()::timestamp_ntz as _dbt_updated_at
from {{ ref('int_order_lines_unioned') }}

{% if is_incremental() %}
where _loaded_at > (select coalesce(max(_loaded_at), '1900-01-01'::timestamp_ntz) from {{ this }})
{% endif %}
