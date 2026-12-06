# Owner: Personi 1
# sysbench 1.0.20 nga Debian 12 (i ndertuar me drivers MySQL dhe PostgreSQL).
FROM debian:12.7-slim
RUN apt-get update \
 && apt-get install -y --no-install-recommends sysbench \
 && rm -rf /var/lib/apt/lists/*
ENTRYPOINT ["sysbench"]
