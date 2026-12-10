# Cloud Cost Optimizer & Remediation Engine (CCO)

CCO reads AWS and Azure billing exports and resource inventories, finds orphaned and idle resources, puts a monthly price on each one, and generates the commands to remove them. It never runs those commands itself.

Status: under construction. The full README arrives in task T9.1.

* API: FastAPI (Python 3.12), served under `/api/v1`, with OpenAPI docs at `/docs`.
* Dashboard: React, TypeScript, and Vite.
* Database: SQLite by default, PostgreSQL in Docker.

## Specification

The spec lives in [`specs/`](specs/). Start with [`CLAUDE.md`](CLAUDE.md).

## Quick start

Needs Python 3.12 with [uv](https://docs.astral.sh/uv/) and Node.js 24.

```bash
make install                                   # backend and dashboard dependencies
CCO_DEMO_MODE=true make dev                    # API on :8000, dashboard on :5173
# Open http://localhost:5173 and click "Load demo data".
make test                                      # backend and dashboard tests
uv run scripts/screenshots.py                  # browser check of the main journeys (build the dashboard first)
```

![Overview page with demo data](docs/screenshots/overview.png)

## Licence

MIT. See [LICENSE](LICENSE).
