# Code review 1: four reviewers, all comments resolved

After milestones M0 to M6, four review agents read the code in parallel. Each one only wrote comments; the development agent fixed every comment, added tests for each fix, and updated the design where behavior changed.

The review criteria were the same for all four:

- Industry best practices for the language and framework.
- Simple, readable code that is not over-engineered.
- Docstrings and JSDoc on every module, class, and exported function.
- Clear module boundaries and no repeated code.
- Correct business logic.

| Reviewer | Area | Fixed in |
|---|---|---|
| 1 | Ingestion and data layer: parsers, inventory, models, migrations, ingestion service | `0380732` |
| 2 | Rules, pricing, analysis, and remediation | `daab42e` |
| 3 | HTTP API, app wiring, query services, live AWS scanner, IAM policy | `0380732`, `10c333e` |
| 4 | Dashboard, its tests, build, and CI | `5879545`, the commit that adds this file |

## Backend (reviewers 1 to 3)

- **Ingestion.**
  - Gzip and decompression bombs are capped (`CCO_MAX_UNCOMPRESSED_MB`), and corrupt gzip files are rejected.
  - Hostile JSON (deep nesting, `NaN`) is refused, along with out-of-range dates and amounts and over-long text.
  - A file with no valid row returns 422 `no_valid_rows`.
  - An empty inventory no longer marks every resource gone, and rejected rows are not marked gone.
  - An inventory uploaded with a billing `source_type` is refused.
- **API.**
  - Every route documents its error envelope in OpenAPI.
  - 405 responses keep their `Allow` header.
  - The API key is a `SecretStr`.
  - The upload size limit applies before the body is read.
  - Sorting by severity works, search treats `%` and `_` as literal text, and page numbers are capped.
- **Scanner.**
  - Clients use standard retries and timeouts.
  - Gateway load balancers are skipped.
  - NAT traffic uses both byte metrics.
  - The IAM policy test proves the scanner calls exactly the actions in the policy.
  - A scan reports success only after its analysis finishes.
  - Scans left unfinished by a restart are marked failed at startup.
- **Rules and pricing.**
  - Shared draft builders replace repeated code, and ages compare as `timedelta`, not whole days.
  - The billing window counts rows that overlap it, so monthly rows count.
  - A stopped instance whose volume is not described costs `unknown` rather than an understated estimate.
  - Partial days are rounded in the cost basis.
- **Remediation.**
  - Validators accept ASCII only (a Unicode digit is not `\d`), and each Azure resource type has its own pattern.
  - Templates own risk and reversibility.
- **Contract.**
  - Status and enum fields are typed as exact values in OpenAPI, so the dashboard's types catch wrong values. This caught three wrong test fixtures.
- **Tests.**
  - Warnings now fail the suite. This found a deprecated SQLAlchemy call and a leaked PostgreSQL connection in a test, both fixed.

## Dashboard (reviewer 4, 24 comments)

| # | Comment | Resolution |
|---|---|---|
| 1 | Clickable rows are mouse-only | The first cell of each row is a real link (Findings and the Overview top 10) |
| 2 | Drawer is not a real modal | Native `<dialog>` with `showModal`; focus returns to the opener; the backdrop click closes it |
| 3 | Copy fails silently without clipboard access | Falls back to selecting the command, with a live status message; its timer is cleared on unmount |
| 4 | Filter inputs go stale and commit only on blur | Fields reset from the URL and commit on Enter or blur; the last checked status cannot be unchecked |
| 5 | Empty states missing (R7.8) | Shared `NoDataYet` on Overview, Findings, and History; charts say "No open waste." |
| 6 | Upload errors hide the API's details | Shows the columns found, inventory problems, sample rows, and what replacing a duplicate does |
| 7 | A scan that ends before the first poll never refreshes the page | The started scan seeds the cache, so the finish is always seen (a test proves it fails without this) |
| 8 | Any running scan blocks the button forever | Only a scan started on the page blocks it; polling stops after 15 minutes with a message |
| 9 | Selection survives filter changes | Selection clears on filter or sort change; "Clear selection" button |
| 10 | Row keys by index, unclear labels, sort arrows read aloud | Keys by ID, checkbox labels name the resource, and arrows are `aria-hidden` |
| 11 | Tabs lack ARIA wiring and keyboard support | `aria-controls` and `aria-labelledby` links; arrows, Home, and End move between tabs (roving tabindex) |
| 12 | Status change type written by hand | `FindingStatusChange` comes from the generated `FindingPatch` type; typed transition table |
| 13 | Non-null assertions in query functions | `skipToken` |
| 14 | A render error blanks the whole app | `RouteErrorBoundary` inside the layout, reset on navigation |
| 15 | Download link detached and revoked at once | `lib/download.ts` attaches the link and revokes the URL after a delay |
| 16 | Run chart lives in a page; money formatters repeated | `RunTrendChart` in `components/charts`; shared tick, tooltip, and legend helpers |
| 17 | Inline error markup repeated | `InlineError` component |
| 18 | Result cards are not announced | Scan and upload results sit in polite live regions |
| 19 | Missing JSDoc, wrong requirement IDs, palette not checked | JSDoc throughout; R7.6 and R1.12 references fixed; palette replaced with one that passes a color-blindness validator, with at most 8 series (the rest fold into "Other") |
| 20 | Tests missing for the above; wrong fixtures | Tests for every fix (72 in total); fixtures typed by the narrowed contract |
| 21 | No accessibility lint | oxlint `jsx-a11y` plugin enabled, with zero warnings |
| 22 | Duplicate state for the last uploaded file | Reads `upload.variables` |
| 23 | Past-the-end page and capped history are confusing | "Go to last page"; History says "Latest N of M runs." |
| 24 | CI type-checks twice; `make lint` skips types; wrong `fmt` label | One type check (in the build); `make lint` runs it; labels fixed |

## Verification

- **Backend:** Ruff is clean. 408 tests pass on SQLite (coverage 98.15%) and on PostgreSQL 16, with warnings treated as errors.
- **Dashboard:** oxlint with the jsx-a11y plugin reports zero warnings, the strict TypeScript check passes, 72 Vitest tests pass, and the production build succeeds.
- **End to end:** the Playwright journeys in `scripts/screenshots.py` pass against the built app and a real server, covering:
  - the empty state, then loading the demo data
  - the findings table, the drawer, and acknowledging a finding
  - downloading a script, then checking it with `bash -n`
  - uploading a FOCUS file
  - the Rules and History pages
