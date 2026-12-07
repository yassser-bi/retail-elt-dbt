-- One row per sales order item: the latest version across all loaded files.
-- Handles first loads, later changes (AEDAT) and resent / overlapping exports.
with source as (
    select * from {{ source('sap', 'sap_sales_orders') }}
),

typed as (
    select
        vbeln || '-' || posnr                       as order_line_id,
        vbeln                                       as sales_order_id,
        posnr                                       as line_number,
        kunnr                                       as customer_id,
        matnr                                       as product_id,
        {{ parse_sap_date('erdat') }}               as order_date,
        {{ parse_sap_date('aedat') }}               as changed_date,
        {{ parse_german_decimal('kwmeng', 3) }}     as quantity,
        {{ parse_german_decimal('netwr') }}         as net_amount,
        waerk                                       as currency,
        _source_file,
        _file_hash,
        _loaded_at
    from source
)

select *
from typed
qualify row_number() over (
    partition by order_line_id
    order by coalesce(changed_date, order_date) desc, _loaded_at desc, _source_file desc
) = 1
