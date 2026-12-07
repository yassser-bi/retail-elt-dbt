{% snapshot snap_sap_customers %}
{{
    config(
        unique_key='customer_id',
        strategy='check',
        check_cols=['customer_name', 'city', 'postal_code', 'country_code']
    )
}}
select customer_id, customer_name, city, postal_code, country_code
from {{ ref('stg_sap__customers') }}
{% endsnapshot %}
