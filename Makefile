-include .env
export

.PHONY: install data load build docs test all

install:
	pip install -r requirements.txt

data:            ## generate 3 days of sample SAP + shop files into data/landing
	python data_generator/generate_data.py --out data/landing --days 3

load:            ## load new landing files into Snowflake RAW (resent files are skipped)
	python -m ingestion.loader --landing data/landing

build:           ## run snapshots, models and all tests in dependency order
	cd dbt && DBT_PROFILES_DIR=. dbt build

docs:            ## generate and serve dbt docs with lineage graph
	cd dbt && DBT_PROFILES_DIR=. dbt docs generate && DBT_PROFILES_DIR=. dbt docs serve

test:            ## python lint + unit tests
	ruff check . && pytest -q

all: data load build
