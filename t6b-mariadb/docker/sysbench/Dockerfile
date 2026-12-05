FROM debian:12.7-slim
RUN apt-get update && apt-get install -y --no-install-recommends sysbench && rm -rf /var/lib/apt/lists/*
ENTRYPOINT ["sysbench"]
