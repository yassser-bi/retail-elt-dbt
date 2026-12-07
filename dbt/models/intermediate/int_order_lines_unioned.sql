-- ERP and online shop order lines in one shape.
with erp as (
    select
        'ERP-' || order_line_id         as order_line_id,
        'ERP'                           as channel,
        sales_order_id                  as order_id,
        order_date,
        customer_id,
        product_id,
        quantity,
        net_amount,
        currency,
        _source_file,
        _loaded_at
    from {{ ref('stg_sap__sales_orders') }}
),

shop as (
    select
        'SHOP-' || order_line_id                    as order_line_id,
        'ONLINE_SHOP'                               as channel,
        shop_order_id                               as order_id,
        created_at::date                            as order_date,
        'WEB-' || md5(customer_email)               as customer_id,
        product_id,
        quantity,
        round(quantity * unit_price_net, 2)         as net_amount,
        currency,
        _source_file,
        _loaded_at
    from {{ ref('stg_shop__order_lines') }}
)

select * from erp
union all
select * from shop
