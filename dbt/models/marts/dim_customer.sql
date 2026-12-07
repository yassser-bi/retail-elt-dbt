-- SCD type 2 customer dimension built from the snapshot: one row per customer version.
select
    customer_id,
    customer_name,
    city,
    postal_code,
    country_code,
    dbt_valid_from                      as valid_from,
    dbt_valid_to                        as valid_to,
    dbt_valid_to is null                as is_current,
    dbt_scd_id                          as customer_version_id
from {{ ref('snap_sap_customers') }}
