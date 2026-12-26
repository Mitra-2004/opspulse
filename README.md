# OpsPulse

OpsPulse is an interview demo for service-health monitoring and incident triage. It shows latency, error rate, health and the last twelve samples for four fictional services. All telemetry is simulated. Incident records and their timelines persist in SQLite.

## Run locally

Python 3.9+ is required. No package installation is needed.

```sh
python3 app.py
```

Open [http://127.0.0.1:8000](http://127.0.0.1:8000). The first start creates `opspulse.sqlite3` and seeds the dashboard. To start a fresh demo while keeping the original database, set `OPSPULSE_DB` to a new file path.

## Demo in 90 seconds

1. Point out the degraded Job Runner and its latency and error rate.
2. Report a SEV-2 incident or use the seeded one. Start the investigation.
3. Choose **Job Runner recovery** and click **Run simulation**. The service becomes healthy. Resolve the incident explicitly and expand **View timeline**.
4. Refresh to show persisted state. The integration test also verifies state across a server restart.

## Architecture

```text
Browser (HTML / CSS / JavaScript)
  └─ JSON over HTTP → app.py (routes and validation)
                      └─ store.py (SQL and transactions)
                         ├─ services → samples
                         └─ services → incidents → incident_events
```

Healthy means latency below 300 ms and error rate below 2%. Critical means latency at least 700 ms or error rate at least 5%. Other samples are degraded. The simulator appends samples on demand. Health changes and incident decisions are independent. State changes and timeline inserts share one write transaction, and repeating an outdated transition returns HTTP 409.

| Method | Route | Purpose |
|---|---|---|
| GET | `/api/health` | Check app and database availability |
| GET | `/api/dashboard` | Read services, samples and incident timelines |
| POST | `/api/simulate` | Append samples with `{"scenario":"degraded"}` or `{"scenario":"recovered"}` |
| POST | `/api/incidents` | Create an incident with `service`, `title` and `severity` |
| PATCH | `/api/incidents/{id}` | Advance an incident with `{"state":"Investigating"}` or `{"state":"Resolved"}` |

## Tests

```sh
python3 -m unittest -v
```

The suite verifies API and asset delivery, telemetry scenarios, field validation, allowed and rejected transitions, and persistence after restart. Each test uses a temporary database.

## Hosting

Use a Python host with a persistent writable volume. Run `python3 app.py` with `HOST=0.0.0.0`, the host-assigned `PORT` and `OPSPULSE_DB` set to a database path on the volume. Configure `/api/health` for health checks. This is a single-instance demo. Its write controls are shared by visitors, so use synthetic data and restrict access if the demo is exposed outside a trusted audience.

### Vercel deployment

Import this repository as an isolated project and connect a dedicated private Vercel Blob store with its server-side read-write token enabled. The WSGI adapter opens a temporary SQLite copy per request and saves writes to the private store. Conditional writes detect overlapping updates and return HTTP 409 so one visitor cannot silently overwrite another visitor's changes.

## Beginner terminology

- **Latency (ms):** how long a simulated request takes. 500 ms is half a second.
- **Error rate (%):** the fraction of requests failing, expressed as a percentage; 3% means roughly 3 of 100 requests.
- **Service health:** a status calculated from the latest sample, not from the incident log.
- **Incident:** a tracked issue with a severity and a lifecycle. Recovery of telemetry does not automatically resolve an incident.
- **Severity:** SEV-1, SEV-2 and SEV-3 are labels selected when reporting an incident. This demo does not infer them from telemetry.
- **Timeline:** the persisted history of incident state changes, from Open to Investigating to Resolved.

For an interview, describe the data as simulated and distinguish the latest sample from the twelve-point chart. This is not a live monitoring integration.
