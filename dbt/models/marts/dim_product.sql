select
    product_id,
    product_name,
    product_group,
    unit_of_measure,
    created_date
from {{ ref('stg_sap__materials') }}
