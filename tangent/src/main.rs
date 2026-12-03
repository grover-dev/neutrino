/**
 * @brief Telemetry ingest server
 * - single threaded: receive a JSON packet over UDP, check it matches the
 *   Packet envelope, write it to the telemetry table in Postgres/TimescaleDB
 * - the table is created here on startup (the Dockerfile only runs the database)
 * - readers (Grafana, etc...) talk to Postgres directly, nothing is served from here
 */
use postgres::{Client, NoTls};
use serde::Deserialize;
use serde_json::Value;
use std::net::UdpSocket;

/// The envelope every packet must match; anything else is rejected.
#[derive(Deserialize)]
struct Packet {
    source: String,   // which producer, e.g. "boat"
    msg_type: String, // e.g. "blackboard"
    timestamp: i64,   // unix milliseconds, stamped by the producer
    data: Value,      // the message body, stored as-is
}

/* Safe to run on every start: each statement is a no-op if it already exists */
const SCHEMA: &str = "
    CREATE TABLE IF NOT EXISTS telemetry (
        time     TIMESTAMPTZ NOT NULL,
        source   TEXT        NOT NULL,
        msg_type TEXT        NOT NULL,
        data     JSONB       NOT NULL
    );
    SELECT create_hypertable('telemetry', by_range('time'), if_not_exists => TRUE);
    CREATE INDEX IF NOT EXISTS telemetry_source_type_time_idx
        ON telemetry (source, msg_type, time DESC);
";

/* $1 is unix milliseconds, converted to a timestamp by the database */
const INSERT: &str = "
    INSERT INTO telemetry (time, source, msg_type, data)
    VALUES (TIMESTAMPTZ 'epoch' + $1::bigint * INTERVAL '1 millisecond', $2, $3, $4)
";

fn main() {
    // e.g. postgres://postgres:<password>@127.0.0.1:5432/postgres
    let url = std::env::var("DATABASE_URL").expect("DATABASE_URL not set");
    let mut db = Client::connect(&url, NoTls).expect("failed to connect to database");
    db.batch_execute(SCHEMA).expect("failed to create schema");
    let insert = db.prepare(INSERT).expect("failed to prepare insert");

    // FIXME: oh boy how to do socket alloc :kermit-falling:
    let socket = UdpSocket::bind("0.0.0.0:34254").expect("Failed to open socket");
    let mut buffer = [0u8; 65536];

    println!("Initialization completed, running...");

    loop {
        /* Blocks until a packet arrives, so no sleep is needed */
        let Ok((amt, src_addr)) = socket.recv_from(&mut buffer) else {
            continue;
        };

        let packet: Packet = match serde_json::from_slice(&buffer[..amt]) {
            Ok(packet) => packet,
            Err(e) => {
                eprintln!("Rejected packet from {src_addr}: {e}");
                continue;
            }
        };

        if let Err(e) = db.execute(
            &insert,
            &[
                &packet.timestamp,
                &packet.source,
                &packet.msg_type,
                &packet.data,
            ],
        ) {
            /* Exit and let the service manager restart us with a fresh connection */
            eprintln!("Insert failed: {e}");
            std::process::exit(1);
        }
    }
}
