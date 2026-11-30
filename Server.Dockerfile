# Server.Dockerfile — TimescaleDB (PostgreSQL 17), nothing else.
# No tables are created here: the schema is owned by the Rust ingest code,
# which is built and deployed separately and connects on port 5432.
#
#   docker build -f Server.Dockerfile -t neutrino-db .
#   docker run -d --name neutrino-db \
#       -e POSTGRES_PASSWORD=<password> \
#       -p 127.0.0.1:5432:5432 \
#       -v neutrino-db-data:/var/lib/postgresql/data \
#       neutrino-db
#
# The ingest binary then connects with:
#   postgres://postgres:<password>@127.0.0.1:5432/postgres
#
# The port is published on localhost only. Change -p to 5432:5432 if consumers
# on other machines need to reach the database directly.
#
# POSTGRES_PASSWORD is deliberately not set here: pass it at `docker run`.

FROM timescale/timescaledb:latest-pg17

EXPOSE 5432
