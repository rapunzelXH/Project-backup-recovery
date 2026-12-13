Database Backup and Recovery: RPO and RTO (T6-B)

Measures how much data is lost (RPO) and how long recovery takes (RTO) for three backup strategies on PostgreSQL 16.4: logical (pg_dump), physical (pgBackRest) and PITR (physical backup plus archived WAL).

Structure
t6b-postgresql/: complete PostgreSQL track, basis of the paper
t6b-mariadb/: incomplete MariaDB track, not used in the paper
Quick start

From t6b-postgresql/:

bash
python3 -m pip install -r requirements.txt
python3 -m analysis.analyze --dbms pg     # analyse the existing results (no Docker needed)

Full rerun needs Docker. See t6b-postgresql/README.md.

Known issues
Docker Compose file (docker/docker-compose.yml) is missing, so make build fails.
PostgreSQL tests import the MariaDB package, so make test fails.
