# T6-B - rikrijim me nje komande:  make all DBMS=pg   (ose DBMS=mariadb, ose DBMS="pg mariadb")
# Owner: Personi 2
SHELL := /bin/bash
DBMS ?= pg mariadb
PY   ?= python3

.PHONY: all setup build versions test golden pilot run run-main run-writeload analyze analyze-own overleaf clean-volumes help

help:
	@echo "make setup | build | versions | test | golden | pilot | run | analyze | all"

all: setup build versions test golden run analyze

setup:
	$(PY) -m pip install -r requirements.txt

build:
	docker pull debian:12.7-slim
	docker pull mariadb:11.4.3
	docker compose -f docker/docker-compose.yml --profile tools build

versions:
	$(PY) -m runner.versions

test:
	$(PY) -m pytest -q tests

golden:
	for d in $(DBMS); do $(PY) -m runner.prepare_golden --dbms $$d || exit 1; done

pilot:
	for d in $(DBMS); do $(PY) -m runner.run_matrix --dbms $$d --pilot || exit 1; done

run:
	for d in $(DBMS); do $(PY) -m runner.run_matrix --dbms $$d || exit 1; done

run-main:
	for d in $(DBMS); do $(PY) -m runner.run_matrix --dbms $$d --only main || exit 1; done

run-writeload:
	for d in $(DBMS); do $(PY) -m runner.run_matrix --dbms $$d --only writeload || exit 1; done

analyze:
	$(PY) -m analysis.analyze

# analiza vetem per DBMS-ne tende -> results/analysis_<dbms>/  (perdor: make analyze-own DBMS=pg)
analyze-own:
	for d in $(DBMS); do $(PY) -m analysis.analyze --dbms $$d || exit 1; done

overleaf:
	rm -rf /tmp/overleaf_t6b && mkdir -p /tmp/overleaf_t6b/results
	cp paper/main.tex /tmp/overleaf_t6b/
	cp -r paper/sections /tmp/overleaf_t6b/
	for d in results/analysis_pg results/analysis_mariadb results/tables results/figures; do \
	  if [ -d $$d ]; then cp -r $$d /tmp/overleaf_t6b/results/; fi; done
	sed -i 's#\.\./results/#results/#g' /tmp/overleaf_t6b/main.tex /tmp/overleaf_t6b/sections/*.tex
	cd /tmp/overleaf_t6b && rm -f $(CURDIR)/overleaf_t6b.zip && zip -qr $(CURDIR)/overleaf_t6b.zip .
	@echo "-> overleaf_t6b.zip (Overleaf: New Project -> Upload Project)"

clean-volumes:
	docker compose -f docker/docker-compose.yml down -v
	docker run --rm -v $(CURDIR)/volumes:/v debian:12.7-slim bash -c 'rm -rf /v/*'
