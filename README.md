# Cloud Cost Optimizer & Remediation Engine (CCO)

CCO reads AWS and Azure billing exports and resource inventories, finds orphaned and idle resources, puts a monthly price on each one, and generates the commands to remove them. It never runs those commands itself.

Status: under construction. The full README arrives in task T9.1.

* API: FastAPI (Python 3.12), served under `/api/v1`, with OpenAPI docs at `/docs`.
* Dashboard: React, TypeScript, and Vite.
* Database: SQLite by default, PostgreSQL in Docker.

## Specification

The spec lives in [`specs/`](specs/). Start with [`CLAUDE.md`](CLAUDE.md).

## Quick start

```bash
make dev    # API on http://localhost:8000, dashboard on http://localhost:5173
make test
```

## Licence

MIT. See [LICENSE](LICENSE).
