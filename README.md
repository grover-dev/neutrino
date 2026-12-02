# Documentation

See docs/ for details on system architecture.

# Building

To build for arm64:

# Build the custom container locally

docker build -t cross-custom-udev-image -f Cross.Dockerfile .

# Run your usual cross-compilation command

cross build --target aarch64-unknown-linux-gnu --release

Deployment is handled via the deployment script `deployment/deploy.py`. This script reads in `deployment/targets.yaml` and copies the source files to the destination and runs any associated commands.

# Telemetry server (TimescaleDB + ingest)

Deployed: fill in `.env` first (`POSTGRES_PASSWORD`, `TAILSCALE_IP`).
Local: add `--env-file .env.local` after `docker compose` in every command below.

Build the ingest binary:

    rustup target add x86_64-unknown-linux-musl
    cargo build --release -p server --target x86_64-unknown-linux-musl

Start, or update after a rebuild:

    docker compose up -d --build

Status and logs:

    docker compose ps
    docker compose logs -f ingest

Send a test packet and read it back:

    echo '{"source":"test","msg_type":"blackboard","timestamp":1796000000000,"data":{"v":48.1}}' | nc -u -w1 <TAILSCALE_IP> 34254
    docker compose exec db psql -U postgres -c "SELECT * FROM telemetry;"

Stop (keeps data):

    docker compose down

Stop and wipe the database:

    docker compose down -v
