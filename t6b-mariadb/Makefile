SHELL := /bin/bash
.RECIPEPREFIX := >
DBMS ?= mariadb
PY ?= python3

.PHONY: setup build test golden pilot run-main run-writeload analyze-own

setup:
> $(PY) -m pip install -r requirements.txt

build:
> docker pull debian:12.7-slim
> docker pull mariadb:11.4.3
> docker compose -f docker/docker-compose.yml --profile tools build sysbench

test:
> $(PY) -m compileall -q common mariadb runner analysis
> $(PY) -m runner.run_matrix --dbms $(DBMS) --list --limit 3

golden:
> $(PY) -m runner.prepare_golden --dbms $(DBMS)

pilot:
> $(PY) -m runner.run_matrix --dbms $(DBMS) --pilot

run-main:
> $(PY) -m runner.run_matrix --dbms $(DBMS) --only main

run-writeload:
> $(PY) -m runner.run_matrix --dbms $(DBMS) --only writeload

analyze-own:
> $(PY) -m analysis.analyze --dbms $(DBMS)

