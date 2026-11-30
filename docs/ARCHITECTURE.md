# System Architecture

## 1. Architectural Style

FreshTrack uses a client–server design. One Python process serves the browser assets and delegates inventory operations to a SQLite-backed module. A group member can run the same application from CMD or in a single container. Transactional storage keeps station events and reports consistent across browser requests.

## 2. Component Interaction Diagram (Mermaid)

```mermaid
flowchart TD
    Staff["Staff or manager"] --> UI["Browser dashboard"]
    UI --> Forms["Entry and review forms"]
    UI --> Sim["Station simulator"]
    Forms --> HTTP["Python HTTP controller"]
    Sim --> HTTP
    HTTP --> Session["Demo session and role checks"]
    HTTP --> Rules["Inventory rules"]
    Rules --> DB[("SQLite")]
    Rules --> Export["Waste CSV"]
    Export --> UI
```

## 3. Data Flow & Execution Lifecycle

1. **Ingestion.** The simulator sends a device ID, its ingredient ID, status and net weight. The server checks the signed-in role and supplies the sample time when the client omits it. A valid station reading ranges from zero to 10 kg. A zero reading represents an empty container.
2. **Processing.** The inventory module validates the device mapping, time, weight and status. It counts two consecutive valid values strictly below the threshold, within an uninterrupted 120-second reporting interval. An invalid or at-threshold reading breaks the sequence. If a new threshold puts the last sample below the limit, the display says **Awaiting new reading** until a sample arrives under the new settings. At a reporting age of 120 seconds the station is stale. Stale and invalid stations retain the last valid weight and suspend reorder suggestions.
3. **Persistence and response.** SQLite stores weights in integer grams. A write transaction validates current state and commits an entire change. Replayed samples with the same device, time and value are idempotent. Conflicting or out-of-order samples return HTTP 409. A fresh recommendation is `max(0, target stock − measured stock)`. A manager’s decision identifies its source reading and target so a decision cannot silently apply to a replacement reading.
4. **Staff records and reports.** Delivery, waste and correction entries store a quantity, author and time. Waste also stores a reason. The event ledger explains a change that the scale may already have measured. The dashboard gets its physical stock from valid readings. Waste totals group all waste entries by ingredient and reason and use the same aggregation for the screen and CSV.

## 4. Architecture Decision Records (ADRs)

| Decision | Context and choice | Trade-off |
| :--- | :--- | :--- |
| ADR-01 · Simulated input | Phase 1 anticipates hardware delays. The browser simulator exercises the same application rules with explicit device and ingredient IDs. | Calibration, device authentication and physical accuracy require real stations. |
| ADR-02 · Embedded SQLite | Five stations at one restaurant need persistence. A single database file and serialized writes keep setup small and retries predictable. | Writes share one database. A named Docker volume carries the file across disposable containers. |
| ADR-03 · Separate measurements and entries | Discarded food may already be reflected in a scale reading. Store staff explanations in an independent ledger. | A staff entry appears immediately in the activity log; the next valid measurement establishes physical stock. |
| ADR-04 · One process with demo roles | The lab needs a small application that a reviewer can launch locally. Server-side checks cover the two shared demo accounts. | Sessions expire on restart. Individual accounts, TLS, automated backups and performance validation belong to the restaurant pilot. |
