-- Current state of each customer: latest record by load time.
with source as (
    select * from {{ source('sap', 'sap_customers') }}
)

select
    kunnr                           as customer_id,
    name1                           as customer_name,
    ort01                           as city,
    pstlz                           as postal_code,
    land1                           as country_code,
    {{ parse_sap_date('erdat') }}   as created_date,
    _source_file,
    _loaded_at
from source
qualify row_number() over (partition by kunnr order by _loaded_at desc, _source_file desc) = 1
