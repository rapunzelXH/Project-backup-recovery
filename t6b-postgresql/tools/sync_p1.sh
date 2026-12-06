#!/usr/bin/env bash
# Owner: Personi 1. Kopjon VETEM skedaret e Personit 1 nga dosja e punes ($RUN) ne dosjen Git ($GIT),
# ben commit me emrin tend dhe push ne GitHub. Mund ta ekzekutosh sa here te duash, ne cdo kohe.
#   bash $RUN/tools/sync_p1.sh "mesazhi i commit-it"
set -uo pipefail
RUN="${RUN:?Vendos RUN (dosja e punes), shih Hapin 6}"
GIT="${GIT:?Vendos GIT (dosja e repo-s), shih Hapin 16}"
MSG="${1:-Personi 1: perditesim}"
cd "$GIT" || exit 1
if git rev-parse --verify HEAD >/dev/null 2>&1; then git pull --rebase -q || { echo "git pull deshtoi"; exit 1; }
else git symbolic-ref HEAD refs/heads/main; git pull -q origin main 2>/dev/null || true; fi
cd "$RUN"
for p in docker/postgres docker/sysbench common/util.py common/config.py common/ledger_writer.py common/rpo.py common/workload.py common/monitor.py pg paper/sections/p1_introduction.tex paper/sections/p1_related_work.tex paper/sections/p1_study_design.tex paper/sections/p1_results_postgresql.tex paper/sections/p1_threats.tex paper/sections/p1_references.tex results/raw/runs_pg.jsonl results/raw/pg results/golden/pg_small.json results/golden/pg_large.json results/analysis_pg screenshots/*_P1.png screenshots/S04_*.png screenshots/S12_*.png slides/*P1* tools/sync_p1.sh; do
  [ -e "$p" ] || continue
  mkdir -p "$GIT/$(dirname "$p")"
  cp -a "$p" "$GIT/$(dirname "$p")/"
  (cd "$GIT" && git add -- "$p")
done
# versionet e kompjuterit tend -> results/versions_P1.json
v=$(ls results/versions_*.json 2>/dev/null | grep -v '_P[12].json' | head -1)
if [ -n "$v" ]; then mkdir -p "$GIT/results"; cp "$v" "$GIT/results/versions_P1.json"; (cd "$GIT" && git add results/versions_P1.json); fi
cd "$GIT"
if git diff --cached --quiet; then echo "Asgje e re per commit."; else git commit -q -m "$MSG" && echo "Commit: $MSG"; fi
git push -u -q origin main 2>/dev/null || { git pull --rebase -q origin main && git push -u -q origin main; } && echo "Push OK ->  $(git remote get-url origin)"
