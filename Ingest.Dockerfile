# Ingest.Dockerfile — runtime image for the prebuilt telemetry ingest binary
# (the server crate). Nothing is compiled here; build the binary first:
#
#   rustup target add x86_64-unknown-linux-musl
#   cargo build --release -p server --target x86_64-unknown-linux-musl
#
# The musl target gives a static binary, so it does not depend on the C
# library of the machine it was built on. Built and run via compose.yaml.

FROM alpine:3

COPY target/x86_64-unknown-linux-musl/release/server /usr/local/bin/server

# No root needed: the app only opens a UDP socket and a database connection.
USER nobody

CMD ["server"]
