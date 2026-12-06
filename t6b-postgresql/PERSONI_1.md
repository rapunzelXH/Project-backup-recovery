# 🟦 PERSONI 1: PostgreSQL. Punë plotësisht e PAVARUR, hap pas hapi

**Çfarë bën ti:** gjithë eksperimentin për **PostgreSQL 16.4**, me tri strategjitë (pg_dump, pgBackRest, PITR me WAL), tre skenarët dhe dy madhësitë (2.5 GB dhe 10 GB). Pastaj analizën e PostgreSQL dhe pjesët e tua të paper-it dhe të slajdeve.

**Pse je i pavarur:**

- Ke **gjithë kodin** në kompjuterin tënd, pra nuk të duhet asgjë nga Personi 2 për të punuar.
- Rezultatet e tua janë vetëm për PostgreSQL, të ndara nga ato të MariaDB.
- Pjesët e paper-it i shkruan në **skedarët e tu** (`paper/sections/p1_*.tex`).
- Në GitHub bën push **kur të duash**, me skriptin `tools/sync_p1.sh`. Nuk ka radhë dhe nuk ka konflikte.

Takoheni vetëm në **"HAPAT E FUNDIT"**, kur të dy keni mbaruar.

**Simbolet:**

- 📸 = screenshot (`Shift+PrtSc`) → ruaje te `$RUN/screenshots/` me emrin e dhënë
- 💾 = dërgo në GitHub me skriptin tënd

---

## PJESA A: PËRGATITJA (~1 orë)

### HAPI 1: Kontrollo kompjuterin
```bash
lsb_release -a     # Ubuntu 22.04 ose 24.04
nproc              # CPU: mirë 4+
free -h            # RAM: mirë 8 GB+
df -h ~            # hapësira e lirë ("Avail"): duhet 60 GB+
```
Nëse nuk ke 60 GB të lira, përdor hard disk të jashtëm (Hapi 5).

### HAPI 2: Paketat bazë
```bash
sudo apt update
sudo apt install -y git make unzip curl ca-certificates python3 python3-venv python3-pip htop
```

### HAPI 3: Docker
```bash
sudo install -m 0755 -d /etc/apt/keyrings
sudo curl -fsSL https://download.docker.com/linux/ubuntu/gpg -o /etc/apt/keyrings/docker.asc
sudo chmod a+r /etc/apt/keyrings/docker.asc
echo "deb [arch=$(dpkg --print-architecture) signed-by=/etc/apt/keyrings/docker.asc] https://download.docker.com/linux/ubuntu $(. /etc/os-release && echo "${UBUNTU_CODENAME:-$VERSION_CODENAME}") stable" | sudo tee /etc/apt/sources.list.d/docker.list > /dev/null
sudo apt update
sudo apt install -y docker-ce docker-ce-cli containerd.io docker-buildx-plugin docker-compose-plugin
sudo usermod -aG docker $USER
newgrp docker
docker --version && docker compose version && docker run --rm hello-world
```
📸 **S01_docker_P1.png**: daljet me "Hello from Docker!".

Nëse më vonë del `permission denied ... docker.sock`, bëj log out / log in.

### HAPI 4: Pa gjumë gjatë matjeve
```bash
sudo systemctl mask sleep.target suspend.target hibernate.target hybrid-sleep.target
```
Laptopi në korrent, me kapak hapur.

### HAPI 5: (Vetëm nëse s'ke hapësirë) Hard disk i jashtëm
Disku duhet të jetë **ext4**. NTFS/exFAT nuk funksionojnë, sepse nuk ruajnë lejet e skedarëve që u duhen databazave.
```bash
lsblk -f                         # gjej diskun, p.sh. sdb1, dhe shiko FSTYPE
```
Nëse FSTYPE **nuk** është ext4, duhet formatuar. ⚠️ **KJO FSHIN GJITHÇKA NË ATË DISK.**
```bash
sudo umount /dev/sdb1
sudo mkfs.ext4 -L t6b /dev/sdb1
```
Montimi (bëje edhe pas çdo rinisjeje të kompjuterit):
```bash
sudo mkdir -p /mnt/t6b
sudo mount /dev/sdb1 /mnt/t6b
sudo chown $USER:$USER /mnt/t6b
df -h /mnt/t6b          # duhet ≥ 60 GB të lira
```

### HAPI 6: Dosja e punës ($RUN) me gjithë kodin
Shkarko `t6b-recovery.zip` te `~/Downloads/`. Zgjidh **njërën** nga dy mënyrat:
```bash
# A) në diskun e kompjuterit:
echo 'export RUN=~/t6b-run' >> ~/.bashrc
# B) në hard diskun e jashtëm (Hapi 5):
echo 'export RUN=/mnt/t6b/t6b-run' >> ~/.bashrc
```
Pastaj:
```bash
echo 'export GIT=~/t6b-git' >> ~/.bashrc       # dosja e GitHub-it (Hapi 16)
source ~/.bashrc
unzip -o ~/Downloads/t6b-recovery.zip -d /tmp/t6b-pkg
mv /tmp/t6b-pkg/t6b-recovery "$RUN"
cd "$RUN" && ls
```
**Pse dy dosje:**

- `$RUN` është vendi ku **punon dhe ekzekuton**. Ka gjithë kodin, prandaj s'të duhet Personi 2.
- `$GIT` është vetëm për GitHub. Aty shkojnë **vetëm skedarët e tu**, me skriptin `sync_p1.sh`.

### HAPI 7: Instalimi + testet
```bash
cd "$RUN"
python3 -m venv .venv
source .venv/bin/activate        # ⚠️ këtë e shkruan në ÇDO terminal të ri: cd "$RUN" && source .venv/bin/activate
make setup                       # libraritë Python
make build                       # imazhet Docker (10-15 min)
make test                        # duhet: 8 passed
make versions                    # versionet e kompjuterit tënd (për paper-in)
```
📸 **S03_tests_P1.png**: "8 passed" + dalja e `make versions`.

---

## PJESA B: POSTGRESQL DHE TË DHËNAT (~1 orë)

### HAPI 8: Kontrollo PostgreSQL + pgBackRest
```bash
cd "$RUN" && source .venv/bin/activate
mkdir -p volumes/pg_data volumes/pg_repo volumes/pg_backup
docker run --rm -v $PWD/volumes:/v debian:12.7-slim chown 999:999 /v/pg_data /v/pg_repo /v/pg_backup
docker compose -f docker/docker-compose.yml up -d postgres
sleep 15
docker ps
docker exec -u postgres t6b-postgres psql -c "SELECT version();"
docker exec -u postgres t6b-postgres psql -c "SHOW archive_mode;" -c "SHOW wal_level;" -c "SHOW data_checksums;"
docker exec -u postgres t6b-postgres pgbackrest --stanza=main stanza-create
docker exec -u postgres t6b-postgres pgbackrest --stanza=main check
docker exec -u postgres t6b-postgres pgbackrest info
```
Duhet: `archive_mode = on`, `wal_level = replica`, `data_checksums = on`, dhe `check` pa gabim. Kjo do të thotë se arkivimi i WAL funksionon, pra PITR është i mundur.

📸 **S04_postgres_pgbackrest.png**

Pastro:
```bash
docker compose -f docker/docker-compose.yml down
docker run --rm -v $PWD/volumes:/v debian:12.7-slim bash -c 'rm -rf /v/pg_data/* /v/pg_repo/*'
```
Nëse diçka dështon: `docker logs t6b-postgres`. Dërgoja gabimin Claude-it.

### HAPI 9: Të dhënat 2.5 GB + 10 GB (20–40 min makine, MOS e ndërprit)
```bash
make golden DBMS=pg 2>&1 | tee golden_pg.log
cat results/golden/pg_small.json results/golden/pg_large.json
du -sh volumes/golden_pg_*
```
Shënoje `db_bytes`: kjo është madhësia reale që shkruan në paper.

📸 **S06_golden_10GB_P1.png**

---

## PJESA C: PROVA DHE TRE SKENARËT (~1 orë)

### HAPI 10: Provë me 1 ekzekutim (~6–10 min)
```bash
python3 -m runner.run_matrix --dbms pg --pilot --limit 1 -v 2>&1 | tee test1_pg.log
```
Në fund duhet: `status=done RTO=...s RPO=... tx`.

📸 **S07_first_run_P1.png**

Nëse del `harness_error`:
```bash
python3 -c "import json,glob; d=json.load(open(glob.glob('results/raw/pg/*/result.json')[0])); print(d.get('error')); print(d.get('traceback'))"
```
Dërgoja Claude-it. Pas rregullimit:
```bash
rm -f results/raw/runs_pg.jsonl; rm -rf results/raw/pg
```
dhe përsërit Hapin 10.

### HAPI 11: Tre skenarët e humbjes, një nga një (9 ekzekutime, ~50 min)

**Skenari 1: fshirja e gabuar e tabelës.** Kodi bën `DROP TABLE` gjatë ngarkesës, pastaj rikthen me secilën strategji.
```bash
python3 -m runner.run_matrix --dbms pg --pilot --scenario drop_table -v 2>&1 | tee scen1_pg.log
python3 -c "
import json,glob
for f in sorted(glob.glob('results/raw/pg/*drop_table*/result.json')):
    d=json.load(open(f)); print(d['strategy'].ljust(9),'RTO=%.0fs'%(d.get('rto_s') or -1),'| RPO=',d.get('rpo_tx'),'tx /',d.get('rpo_s'),'s | sukses=',d.get('restore_success'),'| target:',d.get('pitr_target'))"
```
📸 **S09a_scenario_drop_P1.png**

**Skenari 2: skedarët e korruptuar.** Kodi mbishkruan 8 faqe me bajte të rastësishëm dhe kontrollon nëse PostgreSQL e zbulon korruptimin.
```bash
python3 -m runner.run_matrix --dbms pg --pilot --scenario corrupt_files -v 2>&1 | tee scen2_pg.log
python3 -c "
import json,glob
for f in sorted(glob.glob('results/raw/pg/*corrupt_files*/result.json')):
    d=json.load(open(f)); print(d['strategy'].ljust(9),'| u zbulua=',d.get('corruption_detected'),'| RTO=%.0fs'%(d.get('rto_s') or -1),'| sukses=',d.get('restore_success')); print('   ',(d.get('detect_msg') or '')[:150])"
```
📸 **S09b_scenario_corrupt_P1.png**: pritet "u zbulua= True" + `invalid page in block ...`.

**Skenari 3: humbja e gjithë instancës.** Kodi fik kontejnerin menjëherë dhe fshin datadir-in. Mbijeton vetëm backup-i dhe arkivi i WAL.
```bash
python3 -m runner.run_matrix --dbms pg --pilot --scenario instance_loss -v 2>&1 | tee scen3_pg.log
python3 -c "
import json,glob
for f in sorted(glob.glob('results/raw/pg/*instance_loss*/result.json')):
    d=json.load(open(f)); print(d['strategy'].ljust(9),'RTO=%.0fs'%(d.get('rto_s') or -1),'| RPO=',d.get('rpo_tx'),'tx /',d.get('rpo_s'),'s | sukses=',d.get('restore_success'))"
```
📸 **S09c_scenario_loss_P1.png**

Gjatë një backup-i, në terminal tjetër:
```bash
docker stats --no-stream
```
📸 **S08_backup_running_P1.png**

**Përmbledhja (9 rreshta, të gjithë `done` dhe `sukses= True`):**
```bash
python3 -c "
import json
for d in map(json.loads, open('results/raw/runs_pg.jsonl')):
    print(d['scenario'].ljust(14), d['strategy'].ljust(9), d['status'].ljust(6), 'RTO=%6.0fs'%(d.get('rto_s') or -1), 'RPO=%5s tx'%d.get('rpo_tx'), 'sukses=',d.get('restore_success'))"
```
📸 **S09d_pilot_summary_P1.png**

**Ruaj dhe FSHI pilotin**, që të mos përzihet me matjet e vërteta:
```bash
mkdir -p ~/pilot_backup_pg && cp -r results/raw ~/pilot_backup_pg/
rm -f results/raw/runs_pg.jsonl && rm -rf results/raw/pg
```

---

## PJESA D: MATJET E PLOTA (~11–13 orë makine, pa praninë tënde)

### HAPI 12: Nis matricën (90 ekzekutime = 3 strategji × 3 skenarë × 2 madhësi × 5 përsëritje)
```bash
cd "$RUN" && source .venv/bin/activate
nohup make run-main DBMS=pg > run_pg.log 2>&1 &
sleep 60 && tail -n 5 run_pg.log
```
📸 **S10_matrix_running_P1.png**: `[1/90]` dhe ETA.

Gjatë kohës që punon, vazhdo me paper-in (Hapi 17).

### HAPI 13: Kontrollo progresin (kur të duash)
```bash
cd "$RUN" && source .venv/bin/activate
tail -n 3 run_pg.log                                       # ETA
grep -c '"status": "done"' results/raw/runs_pg.jsonl       # sa kanë mbaruar
grep -c '"status": "harness_error"' results/raw/runs_pg.jsonl
df -h "$RUN"
```

- **Ndalim:**
```bash
pkill -f run_matrix; docker stop t6b-postgres t6b-sb-run 2>/dev/null
```

- **Rinisje:** vazhdon aty ku mbeti.
```bash
nohup make run-main DBMS=pg > run_pg.log 2>&1 &
```

- Nëse ETA del mbi 20 orë, ose një ekzekutim 10 GB zgjat mbi 25 min: ndalo dhe kalo te profili rezervë 1/4 GB te `config/experiment.yaml`. Pastaj `make golden DBMS=pg`, fshi rezultatet (`rm -f results/raw/runs_pg.jsonl; rm -rf results/raw/pg`) dhe nise përsëri.

### HAPI 14: Ngarkesa e shkrimit (RQ2, 18 ekzekutime, ~1.5–2 orë)
Kur matrica kryesore mbaron, ripërsërit gabimet (nëse ka) dhe nis ngarkesën e shkrimit:
```bash
python3 -c "import json; [print(d['run_id'], (d.get('error') or '')[:150]) for d in map(json.loads, open('results/raw/runs_pg.jsonl')) if d['status']!='done']"
python3 -m runner.run_matrix --dbms pg --only main --retry-errors
nohup make run-writeload DBMS=pg > run_wl_pg.log 2>&1 &
```

### HAPI 15: Analiza e PostgreSQL (kur gjithçka mbaron, ~1 min)
```bash
make analyze-own DBMS=pg
cat results/analysis_pg/summary.json
ls results/analysis_pg/tables results/analysis_pg/figures
```
`summary.json` duhet të ketë `min_n_per_cell: 5` dhe `harness_errors: 0`.

📸 **S11_analysis_summary_P1.png**

Mund ta bësh edhe me rezultate të pjesshme, sa herë të duash, për të parë si po shkon.

---

## PJESA E: GITHUB (kur të duash, sa herë të duash)

### HAPI 16: Lidhja me GitHub dhe push-i
**Një herë:**
```bash
git config --global user.name "EMRI MBIEMRI YT"
git config --global user.email "EMAILI-YT-I-GITHUB"
git config --global pull.rebase true
git config --global init.defaultBranch main
ssh-keygen -t ed25519 -C "EMAILI-YT-I-GITHUB"      # Enter 3 herë
cat ~/.ssh/id_ed25519.pub                           # kopjo rreshtin
```
GitHub → **Settings → SSH and GPG keys → New SSH key** → ngjit → **Add**.
```bash
ssh -T git@github.com                               # "yes" → "Hi <emri>!..."
```
Prano ftesën për repo-n `t6b-recovery` (email ose https://github.com/notifications). Repo-n e krijon Personi 2. Nëse ftesa s'ka ardhur ende, vazhdo punën dhe këtë hap bëje më vonë: asgjë nuk pret për të.

**Një herë, pas ftesës:**
```bash
git clone git@github.com:USERNAME-I-PERSONIT-2/t6b-recovery.git "$GIT"
```

**💾 Push (sa herë të duash):** kopjon vetëm skedarët e tu (kodi PG, rezultatet PG, pjesët e tua të paper-it, screenshot-et _P1), bën commit dhe push.
```bash
bash "$RUN/tools/sync_p1.sh" "PostgreSQL: kodi + rezultatet"
```
Kur ta bësh:

- pas Hapit 7: kodi
- pas Hapit 9: të dhënat
- çdo disa orë gjatë matjeve
- pas Hapit 15: analiza
- pas paper-it dhe slajdeve

---

## PJESA F: PAPER-I DHE SLAJDET (gjatë kohës që punojnë matjet)

### HAPI 17: Shkruaj skedarët e tu të paper-it
Ke 6 skedarë, vetëm të tutë:

| Skedari | Seksioni | Çfarë shkruan |
|---|---|---|
| `paper/sections/p1_introduction.tex` | I. Introduction | gati; ndrysho vetëm [FILL] për kontributin |
| `paper/sections/p1_related_work.tex` | II. Related Work | 2–3 fjali për çdo punim (hapi dhe lexoji) + 2 punime të reja 2019+ + tabela "Closest studies vs. this study" |
| `paper/sections/p1_study_design.tex` | III. Study Design | [FILL] me CPU/RAM/disk nga `results/versions_*.json` dhe madhësitë nga `results/golden/pg_*.json` |
| `paper/sections/p1_results_postgresql.tex` | IV-A. Results PostgreSQL | përgjigjet e RQ1, RQ2, RQ3 për PG (shih më poshtë) |
| `paper/sections/p1_threats.tex` | Threats to Validity | [FILL]: madhësitë, makina, disku i jashtëm (nëse e përdore) |
| `paper/sections/p1_references.tex` | References | ≥10 burime, nga të cilat ≥5 peer-reviewed 2019+. **Mos cito asgjë pa e hapur.** |

Hapi me çdo editor teksti:
```bash
gedit "$RUN/paper/sections/p1_results_postgresql.tex" &
```

**Si i përgjigjesh RQ-ve te `p1_results_postgresql.tex`** (numrat VETËM nga `results/analysis_pg/tables/`):
```bash
libreoffice --calc "$RUN/results/analysis_pg/tables/rq1_rpo_rto_summary.csv"
```

- **RQ1**
  - `rq1_rpo_rto_summary.csv`: RPO/RTO për çdo strategji dhe skenar.
  - `rq1_tests_strategy.csv`: dallimi është i rëndësishëm nëse `mwu_p_holm < 0.05`. `cliffs_delta` jep madhësinë e efektit.
  - `restore_success_rate.csv` dhe `corruption_detection.csv`.
  - Shkruaj: H1, H2, H3 u pranuan apo u refuzuan.
- **RQ2**
  - `rq2_size_scaling.csv`: kolona `scaling_exponent` (≈1 do të thotë rritje lineare).
  - `rq2_write_load.csv`, `rq2_write_load_tests.csv`.
  - Shkruaj: H4, H5.
- **RQ3**
  - `rq3_backup_impact.csv`: TPS dhe P95 para backup-it dhe gjatë tij, plus `wilcoxon_p`.
  - Shkruaj: H6.

Tabelat dhe figurat futen automatikisht në paper. Ti shkruan vetëm tekstin.

**Për ta parë PDF-në (opsionale, vetëm për ty):**
```bash
cd "$RUN" && make overleaf
```
Pastaj në Overleaf: **New Project → Upload Project** → `overleaf_t6b.zip`. Pjesët që i mungojnë Personit 2 shfaqen si **[missing: ...]** me të kuqe. Kjo është normale.

💾 `bash "$RUN/tools/sync_p1.sh" "Paper: seksionet e Personit 1"`

### HAPI 18: Slajdet 1–6
Krijo `slides/T6B_slides_P1.pptx` (mkdir -p "$RUN/slides"):

1. Titulli + emrat
2. Problemi: pse backup-et janë mbrojtja e fundit
3. RQ1–RQ3 + hipotezat H1–H6 (UDHEZUESI.md §3.6)
4. Arkitektura e lab-it + **S04**
5. Tre strategjitë dhe tre skenarët + **S09a, S09b, S09c**
6. Rezultatet e PostgreSQL: `results/analysis_pg/figures/fig_rto_boxplot.png` + `fig_rpo_bar.png` + `fig_rq3_latency.png`

💾 `bash "$RUN/tools/sync_p1.sh" "Slajdet P1 + screenshot-et"`

---

## HAPAT E FUNDIT (kur të dy keni bërë push)

### HAPI 19: Kontrolli i riprodhimit (bonus 2 pikë)
```bash
cd /tmp && rm -rf check && git clone git@github.com:USERNAME-I-PERSONIT-2/t6b-recovery.git check
cd check && python3 -m venv .venv && source .venv/bin/activate
make setup test analyze-own DBMS=pg
diff results/analysis_pg/summary.json "$RUN/results/analysis_pg/summary.json" && echo "IDENTIKE ✔"
```
📸 **S12_reproduction_check.png**: "8 passed" + "IDENTIKE ✔".

```bash
cp ~/Pictures/Screenshots/<foto>.png "$RUN/screenshots/S12_reproduction_check.png"
bash "$RUN/tools/sync_p1.sh" "Kontrolli i riprodhimit"
```

### HAPI 20: Mbrojtja

- Provoni prezantimin bashkë: ti flet për slajdet 1–6.
- Mëso UDHEZUESI.md §9, edhe për MariaDB-në.
- Rikthe gjumin e kompjuterit:
```bash
sudo systemctl unmask sleep.target suspend.target hibernate.target hybrid-sleep.target
```
