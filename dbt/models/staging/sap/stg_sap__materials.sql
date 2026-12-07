with source as (
    select * from {{ source('sap', 'sap_materials') }}
)

select
    matnr                           as product_id,
    maktx                           as product_name,
    matkl                           as product_group,
    meins                           as unit_of_measure,
    {{ parse_sap_date('erdat') }}   as created_date,
    _loaded_at
from source
qualify row_number() over (partition by matnr order by _loaded_at desc, _source_file desc) = 1
