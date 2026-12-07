with source as (
    select * from {{ source('shop', 'shop_orders') }}
),

-- keep only the latest version of each order before flattening its lines
latest_orders as (
    select
        record:order_id::string                  as shop_order_id,
        record:created_at::timestamp_ntz         as created_at,
        record:updated_at::timestamp_ntz         as updated_at,
        lower(record:customer_email::string)     as customer_email,
        record:currency::string                  as currency,
        record:status::string                    as order_status,
        record:lines                             as lines,
        _source_file,
        _loaded_at
    from source
    qualify row_number() over (
        partition by record:order_id::string
        order by record:updated_at::timestamp_ntz desc, _loaded_at desc, _source_file desc
    ) = 1
)

select
    o.shop_order_id || '-' || lpad((l.index + 1)::string, 3, '0')   as order_line_id,
    o.shop_order_id,
    l.index + 1                                                     as line_number,
    o.created_at,
    o.updated_at,
    o.customer_email,
    l.value:sku::string                                             as product_id,
    l.value:quantity::number(18, 3)                                 as quantity,
    l.value:unit_price_net::number(18, 2)                           as unit_price_net,
    o.currency,
    o.order_status,
    o._source_file,
    o._loaded_at
from latest_orders as o,
    lateral flatten(input => o.lines) as l
