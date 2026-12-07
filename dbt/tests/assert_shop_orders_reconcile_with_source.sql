-- Reconciliation: every distinct shop order in RAW appears in the mart with the
-- line count and net total of its latest version. Returns mismatching orders.
with source_latest as (
    select record
    from {{ source('shop', 'shop_orders') }}
    qualify row_number() over (
        partition by record:order_id::string
        order by record:updated_at::timestamp_ntz desc, _loaded_at desc
    ) = 1
),

source_orders as (
    select
        s.record:order_id::string                                                       as order_id,
        count(*)                                                                        as line_count,
        sum(round(l.value:quantity::number(18, 3) * l.value:unit_price_net::number(18, 2), 2)) as revenue
    from source_latest as s,
        lateral flatten(input => s.record:lines) as l
    group by 1
),

mart_orders as (
    select order_id, count(*) as line_count, sum(net_amount) as revenue
    from {{ ref('fct_order_lines') }}
    where channel = 'ONLINE_SHOP'
    group by order_id
)

select
    coalesce(s.order_id, m.order_id)  as order_id,
    s.line_count                      as source_lines,
    m.line_count                      as mart_lines,
    s.revenue                         as source_revenue,
    m.revenue                         as mart_revenue
from source_orders as s
full outer join mart_orders as m on s.order_id = m.order_id
where coalesce(s.line_count, 0) != coalesce(m.line_count, 0)
   or abs(coalesce(s.revenue, 0) - coalesce(m.revenue, 0)) > 0.01
