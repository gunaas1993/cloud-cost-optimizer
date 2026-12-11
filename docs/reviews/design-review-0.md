# Design review 0: the specs, before any code

On 2026-12-10, in the planning session (prompts 0.11 and 0.12 in [prompts.md](../../prompts.md)), the human asked for one more agent to review the design for business-logic flaws and over-engineering, without redesigning anything. A separate review agent read `specs/` and reported 4 must-fix, 8 should-fix, and 3 optional items. The human chose to fix the must-fix and should-fix items in the simplest way and to leave out the optional ones.

The planning agent restored the specs from the copies taken before the review and applied only those 12 fixes. That changed 53 lines: 45 in `specs/02-design.md`, 4 in `specs/01-requirements.md`, 3 in `specs/03-tasks.md`, and 1 in `specs/04-aws-runbook.md`. It added no tables or endpoints. The remediation for finding 42 (design section 9.1) and the worked-example numbers (8.00, 279.45, and 3,353.40 USD) did not change; the reviewer recomputed them.

This record was written in the final check (build prompt 14), from the planning session's transcript.

## Fixed

| # | Kind | Problem | Fix |
|---|---|---|---|
| 1 | Must fix | Running the script with `DRY_RUN=true` would have made real changes, because only the exact value `1` meant a dry run | Only `DRY_RUN=0` runs for real; any other value is a dry run |
| 2 | Must fix | Deleting an inventory file or turning off a rule closed findings as `remediated` and counted their cost as saved | Savings count only when CCO still has a record of the resource and it shows the resource gone or changed. Findings from a turned-off rule are left alone. |
| 3 | Must fix | An idle Elastic IP found from billing data could be counted twice and never close after it was released | Billing data creates a finding only for a resource that is not in the inventory |
| 4 | Must fix | Test T6.4 expected run totals that a one-volume test cannot produce | The test compares the volume's own records exactly, and the run totals as changes: one fewer open finding, 8.00 USD less waste, 8.00 USD more savings |
| 5 | Should fix | A bill with one row per month was read as one day, so its cost was multiplied by 30 | The number of days comes from each row's date range |
| 6 | Should fix | Volumes that AWS keeps after a stopped instance is terminated were counted as saved | They are excluded, and the fix's notes name them |
| 7 | Should fix | Overlapping bills were counted twice, and a failed forced re-upload deleted the earlier, good data | The newest upload wins for each account and period. A failed forced re-upload keeps the earlier data. |
| 8 | Should fix | Re-uploading an inventory never marked missing resources as gone, so Azure findings could never close | An inventory upload is a full snapshot of its accounts: resources it does not list are marked gone, as a scan does |
| 9 | Should fix | Four fix recipes needed values CCO does not store, such as an Elastic IP's allocation ID when only its address is known | Each recipe uses only stored values, or is blocked with a reason |
| 10 | Should fix | The live demo would have failed: the first-boot image build uses enough CPU to hide the idle-instance finding, and the script's y/N prompts need a terminal | CPU measurement is defined exactly, the demo settings loosen the CPU limits (assumption A4), and the real pass runs in a terminal |
| 11 | Should fix | The billing period and "now" came from today's date, so tests would start failing as time passed | The period follows the billing data, and tests use a fixed clock |
| 12 | Should fix | Real FOCUS bills, and Azure files that write dates as month/day/year, would have been misread | Both are handled |

## Left out (optional)

* A stricter identifier check, so that an ID with a trailing newline fails. (The build added it anyway: `test_validators.py` checks IDs with a trailing newline.)
* Shortening `docs/architecture.md`.
* Removing NAT gateway and network-metric scanning.

After the fixes, all 35 diagrams rendered, the 13 JSON examples were valid, and every reference resolved. The script for finding 42 was tested again against a fake `aws` command.
