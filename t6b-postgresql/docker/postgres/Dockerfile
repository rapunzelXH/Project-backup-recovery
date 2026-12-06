# Owner: Personi 1
FROM postgres:16.4-bookworm
# pgBackRest nga repo PGDG (i perfshire ne imazhin zyrtar). Versioni i sakte
# regjistrohet nga `make versions` (pgbackrest version) ne results/versions.lock.
RUN apt-get update \
 && apt-get install -y --no-install-recommends pgbackrest \
 && rm -rf /var/lib/apt/lists/* \
 && mkdir -p /var/log/pgbackrest /var/spool/pgbackrest /var/lib/pgbackrest \
 && chown -R postgres:postgres /var/log/pgbackrest /var/spool/pgbackrest /var/lib/pgbackrest
