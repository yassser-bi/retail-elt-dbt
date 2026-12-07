"""Daily pipeline: load landing files into Snowflake RAW, then build and test the dbt project."""

from __future__ import annotations

from datetime import datetime, timedelta

from airflow import DAG
from airflow.operators.bash import BashOperator

PROJECT_DIR = "/opt/airflow/project"
DBT = f"cd {PROJECT_DIR}/dbt && DBT_PROFILES_DIR=. dbt"

default_args = {
    "owner": "data-engineering",
    "retries": 2,
    "retry_delay": timedelta(minutes=5),
}

with DAG(
    dag_id="retail_elt_daily",
    description="SAP + online shop -> Snowflake RAW -> dbt marts",
    start_date=datetime(2026, 11, 1),
    schedule="0 6 * * *",  # 06:00 Europe/Berlin, before the German business day
    catchup=False,
    default_args=default_args,
    tags=["elt", "snowflake", "dbt"],
) as dag:
    load_raw = BashOperator(
        task_id="load_landing_files_to_raw",
        bash_command=f"cd {PROJECT_DIR} && python -m ingestion.loader --landing data/landing",
    )

    source_freshness = BashOperator(
        task_id="dbt_source_freshness",
        bash_command=f"{DBT} source freshness",
    )

    dbt_build = BashOperator(
        task_id="dbt_build",
        # build = run + test + snapshot in dependency order; a failing test stops downstream models
        bash_command=f"{DBT} build",
    )

    dbt_docs = BashOperator(
        task_id="dbt_docs_generate",
        bash_command=f"{DBT} docs generate",
    )

    load_raw >> source_freshness >> dbt_build >> dbt_docs
