#!/bin/sh
# Starts the engines run.py and project.py need. Stop them: docker rm -f dbtp-postgres dbtp-clickhouse dbtp-trino
set -e
here=$(cd "$(dirname "$0")" && pwd)
docker run -d --name dbtp-postgres -e POSTGRES_PASSWORD=pw -p 127.0.0.1:55432:5432 -m 512m postgres:17-alpine
docker run -d --name dbtp-clickhouse -e CLICKHOUSE_PASSWORD=pw -p 127.0.0.1:58123:8123 -m 1500m \
  -v "$here/clickhouse/no_logs.xml:/etc/clickhouse-server/config.d/no_logs.xml:ro" clickhouse/clickhouse-server:25.8-alpine
docker run -d --name dbtp-trino -p 127.0.0.1:58080:8080 -m 2100m \
  -v "$here/trino/jvm.config:/etc/trino/jvm.config:ro" \
  -v "$here/trino/iceberg.properties:/etc/trino/catalog/iceberg.properties:ro" trinodb/trino:484
