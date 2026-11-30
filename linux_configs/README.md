Hand written service files.

Vehicle:

- bms_client.service
  - Python script that ingests Dyness battery telemetry via bluetooth, converts it to a json format and sends it to the neutrino app.

- vehicle_controller.service
  - Main control application, ingests data from multiple sensors and uses them to steer the vehicle following external commands.

FIXME: Probably move the cloud stuff into a separate directory at some point
Cloud server:

- mpeg_ts_ingest.service:
  - This executes mpeg_ts_ingest.sh which listens to a specific udp socket for MPEG TS traffic. It then converts it to mp4 and saves it to disk.
