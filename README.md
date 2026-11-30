# FreshTrack

FreshTrack is Group 21’s SEG4105 prototype for restaurant inventory and food-waste monitoring. It follows five ingredient containers. The readings in this application are simulated. Staff record inventory events, and managers review reorder suggestions.

## Run locally

From the project root, open Windows Command Prompt and run:

```cmd
py -3.12 server.py
```

Open http://127.0.0.1:8080 in a browser. Keep CMD open while using the application and press Ctrl+C to stop. If the Python launcher is unavailable, use `python server.py` with Python 3.12. The runtime and tests use the Python standard library.

## Try the workflow

1. Inspect the five stations. The initial sample data includes two low Rice readings and one stale Lentils station. A fresh database includes two illustrative waste entries attributed to **Demo seed**.
2. Select **Sign in**. The lab accounts are `manager` / `manager-demo` and `staff` / `staff-demo`. The dashboard can be viewed while signed out.
3. Open **Simulate reading**. Choose Flour, leave its status at Valid, enter **1.000 kg**, and send it. Send a second valid **1.000 kg** reading within 120 seconds. With Flour’s original 1.500 kg threshold, its status passes from **First low reading** to **Low stock**. After a long pause, **Refresh all five stations** sends one valid reading for each station using its last measured weight.
4. Select **Flour**. At its initial target of 6.000 kg, a fresh 1.000 kg reading suggests **5.000 kg**. A manager can acknowledge or dismiss that reading’s suggestion and edit the threshold and target.
5. Use **Log entry** to record waste, a delivery or a signed correction. The measured weight stays at the last valid scale reading. **Activity log** shows the latest 100 entries. **Waste report** totals discarded mass by ingredient and reason and exports the same totals to CSV.
6. Leave a station without another reading for 120 seconds. Its weight remains visible as the last valid value and its reorder suggestion is held. A new valid report restores the current reading.

## Storage and configuration

SQLite creates `data/freshtrack.sqlite3` at first startup. A restart opens the existing file and preserves readings, settings, entries and decisions. Sign-in sessions end when the process stops. To start an independent demonstration, pass `--db data/another-demo.sqlite3`. The optional `--port` (default 8080) and `--host` (default 127.0.0.1) select the listener.

The two published passwords are for the local classroom demo. To override them, set `FRESHTRACK_MANAGER_PASSWORD` and `FRESHTRACK_STAFF_PASSWORD` in the process environment before launch. Each entry records the signed-in demo role and time. The full pilot calls for individual identities, authenticated devices, encrypted transport and tested backups.

## Run the tests

```cmd
py -3.12 -m unittest discover -s tests -v
```

The tests create temporary databases. They cover readings, alerts, stale data, logged quantities, CSV totals, persistence, access checks and the real HTTP request handlers. For an additional TCP-based run on a computer with localhost access:

```cmd
set "FRESHTRACK_TEST_LIVE=1"
py -3.12 -m unittest discover -s tests -v
set "FRESHTRACK_TEST_LIVE="
```

## Run the container

Build the image from this folder in CMD. Stop a native server using port 8080 before starting the container.

```cmd
docker build -t freshtrack:1.0 .
docker run --rm -p 127.0.0.1:8080:8080 -v freshtrack-lab-data:/app/data freshtrack:1.0
```

Open http://127.0.0.1:8080. Docker keeps the SQLite database in the named volume when the container stops.

### Run the published image

The image is also published on Docker Hub as [`vinceints/freshtrack`](https://hub.docker.com/r/vinceints/freshtrack) with the tags `1.0` and `latest`. To run it without building locally:

```cmd
docker run --rm -p 127.0.0.1:8080:8080 -v freshtrack-lab-data:/app/data vinceints/freshtrack:1.0
```

## Pilot scope

The Phase 1 plan covers one restaurant and five physical stations. This lab implements the software workflow using the browser simulator. Station calibration, restaurant deployment, the checking-time study and the 75-reading accuracy test belong to the pilot. The manager places any supplier orders outside FreshTrack.

## Documentation

- [Software Components](docs/COMPONENTS.md)
- [System Architecture](docs/ARCHITECTURE.md)
- [Development Methodology](docs/METHODOLOGY.md)
