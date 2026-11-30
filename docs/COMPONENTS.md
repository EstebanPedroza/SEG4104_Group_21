# Software Components

## 1. Component Inventory

| Component / Module | Directory / File Path | Primary Responsibility | Key Dependencies |
| :--- | :--- | :--- | :--- |
| Dashboard layout and visual states | `static/index.html`, `static/styles.css` | Provide navigation, accessible controls, responsive tables and a shared dialog for station actions. | Browser HTML, CSS and dialog support |
| Browser interaction and station simulator | `static/app.js` | Fetch the five-station snapshot, display stock and activity, collect readings and entries, and submit manager decisions. Refresh stock on a three-second interval and update the stale state at the next expiry. | Browser Fetch API, DOM, Web Crypto, HTTP routes below |
| HTTP controller and demo sessions | `server.py` | Serve three allowlisted assets; parse JSON, issue session cookies, enforce role checks and return HTTP responses. The server binds to the address supplied at startup. | Python `http.server`, `http.cookies`, `secrets`, `hmac`, `threading`; `Inventory` |
| Inventory rules and storage | `inventory.py` | Validate station mappings, weights and time; evaluate consecutive low readings and freshness; save settings, entries and decisions; aggregate waste and produce CSV. | Python `sqlite3`, `decimal`, `csv`; generated `data/freshtrack.sqlite3` |
| Data store | `data/freshtrack.sqlite3` (runtime) | Store stations, readings, entries and manager decisions. Each reading is identified by its device and sample time. | SQLite, created and seeded by `Inventory` on first run |
| Domain verification | `tests/test_inventory.py` | Check five stations, boundary values, correct ledger arithmetic, persistence, repeated submissions and concurrent retries. | Python `unittest`, `tempfile`, `concurrent.futures`; `inventory.py` |
| HTTP integration verification | `tests/test_http.py`, `tests/transport.py` | Exercise real handlers, cookie sessions, author attribution, permission checks, static files and CSV. The default test client supplies HTTP bytes in process. `FRESHTRACK_TEST_LIVE=1` runs the HTTP cases through localhost TCP. | Python `unittest`, `http.client`, `urllib`; `server.py` |
| Runtime and container configuration | `requirements.txt`, `Dockerfile`, `.dockerignore`, `.gitignore` | Declare the standard-library-only environment, build the Linux image, and exclude local data, caches and secrets. | Official `python:3.12-slim` base; Docker for container runs |

## 2. External Interfaces & APIs

The browser and the included simulator use the following routes. POST bodies are JSON objects. Weights are expressed in kg to three decimal places. Times are UTC Unix milliseconds. Browser views display local time.

| Input interface | Output interface or effect |
| :--- | :--- |
| `GET /`, `GET /app.js`, `GET /styles.css` | HTML, JavaScript and CSS for the client. |
| `GET /health` | Checks access to the station table and returns JSON with `status` and `source`. |
| `GET /api/dashboard` | JSON snapshot with five stations, recent samples, last valid weights, settings, alert states, review decisions, latest 100 entries, all-time waste totals, session role and a simulated-data label. |
| `POST /api/session` with `role` and `password`; `POST /api/logout` with `{}` | Establish or revoke an eight-hour, process-local session. Logout clears the cookie. |
| `POST /api/readings` with `device_id`, `ingredient_id`, `status`, `net_kg` and optional `at` | Signed-in simulator writes a valid or invalid reading. The server assigns time when omitted. Invalid readings carry a null or omitted weight. A successful reply returns `at` and `duplicate`. |
| `POST /api/settings` with `device_id`, `threshold_kg` and `target_kg` | Manager changes the station’s limits. Returns `updated`. |
| `POST /api/entries` with `request_id`, `device_id`, `kind`, `quantity_kg`, `reason` and optional `note` | Staff or manager records an event. The server stamps time and author. A duplicate retry reports `duplicate` without changing totals. Waste uses a listed reason. Corrections require a reason and a signed nonzero amount. |
| `POST /api/decisions` with `device_id`, `basis_at`, `target_kg` and `choice` | Manager acknowledges or dismisses the displayed recommendation. A changed or stale basis returns 409. |
| `GET /api/waste.csv` | Download with `ingredient_id, ingredient, reason, entries, waste_kg`. Totals use all retained waste entries. |

Reading example: `{"device_id":"FT-01","ingredient_id":"FLOUR","status":"valid","net_kg":1.250}`. The interface accepts named simulator stations only. Pilot devices and supplier systems have no live connection to this prototype.
