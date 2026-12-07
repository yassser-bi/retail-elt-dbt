-- Reporting table: daily net revenue per sales channel with a running total.
with daily as (
    select
        order_date,
        channel,
        currency,
        count(distinct order_id)    as orders,
        count(*)                    as order_lines,
        sum(quantity)               as units,
        sum(net_amount)             as net_revenue
    from {{ ref('fct_order_lines') }}
    group by order_date, channel, currency
)

select
    *,
    sum(net_revenue) over (
        partition by channel, currency
        order by order_date
        rows between unbounded preceding and current row
    )                                                               as cumulative_net_revenue,
    net_revenue / nullif(sum(net_revenue) over (partition by order_date, currency), 0)
                                                                    as share_of_day_revenue
from daily
