-- Reconciliation: for every order date, the number of ERP order lines and their net
-- revenue in the mart must equal what the raw SAP files contain once each item is
-- reduced to its latest version. Computed straight from RAW, independently of staging.
-- Returns the days that do not match (test passes when no rows come back).
with source_latest as (
    select
        vbeln || '-' || posnr                                                as item_key,
        try_to_date(erdat, 'YYYYMMDD')                                       as order_date,
        try_to_decimal(replace(replace(netwr, '.', ''), ',', '.'), 18, 2)    as net_amount
    from {{ source('sap', 'sap_sales_orders') }}
    qualify row_number() over (
        partition by vbeln, posnr
        order by coalesce(try_to_date(nullif(aedat, ''), 'YYYYMMDD'), try_to_date(erdat, 'YYYYMMDD')) desc,
                 _loaded_at desc, _source_file desc
    ) = 1
),

source_daily as (
    select order_date, count(*) as line_count, sum(net_amount) as revenue
    from source_latest
    group by order_date
),

mart_daily as (
    select order_date, count(*) as line_count, sum(net_amount) as revenue
    from {{ ref('fct_order_lines') }}
    where channel = 'ERP'
    group by order_date
)

select
    coalesce(s.order_date, m.order_date)    as order_date,
    s.line_count                            as source_lines,
    m.line_count                            as mart_lines,
    s.revenue                               as source_revenue,
    m.revenue                               as mart_revenue
from source_daily as s
full outer join mart_daily as m on s.order_date = m.order_date
where coalesce(s.line_count, 0) != coalesce(m.line_count, 0)
   or abs(coalesce(s.revenue, 0) - coalesce(m.revenue, 0)) > 0.01
