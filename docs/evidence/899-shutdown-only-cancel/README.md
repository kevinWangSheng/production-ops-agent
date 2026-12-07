# #899 shutdown-only deadline cancel: measurements and one bounded real Run (2026-12-06)

The deadline cancel paths in `opspilot/tools/http_deadline.py`, `opspilot/investigation/client.py` and `opspilot/observer/prometheus.py` now shut the socket down from the cancelling thread and leave the close to the thread that owns it, as the redis watchdog does since PR #897.

## Lost wakeups, before and after

Bare-socket harness on macOS (Darwin 27.2, Python 3.12.13): a reader thread blocks in `recv` (socket timeout 3 s) on a stalled TCP connection, another thread calls the site's cancel, and a trial counts as a lost wakeup when the reader is still blocked 1 s later. 200 trials per site.

| Site | `main` at `59abfe62` (shutdown + close) | this change (shutdown only) |
| --- | --- | --- |
| `http_deadline` `RequestSockets.abort()` | 2/200 | 0/200 |
| model client `abort()` | 1/200 | 0/200 |
| Observer cut path | 1/200 | 0/200 |

Not measured on Linux; the issue reports no reproduction on Linux CI.

## Bounded real Run on the normal path

One Run at commit `c30f4183`, to show the model client's normal network path still works with the changed `abort()`.

- **How:** `scripts/m1_live_runner.py --lab-round 899-cancel` with `OPSPILOT_TRACE=lab`, against a throwaway PostgreSQL migrated to head (`0029`). Fixture tool, real DeepSeek client (`deepseek-flash`).
- **Result:** 2 of 2 model requests completed (prompt 4810 / completion 2155 tokens, about 12.7 s model time). The Run ended `waiting_human` with `INCOMPLETE_INVESTIGATION` because the runner's default budget is 2 model requests; that ending is the budget, not a transport failure. Known cost upper bound: 0.029412 CNY.
- **Trace:** LangSmith project `opspilot-lab-899-cancel`, read back `found`: https://smith.langchain.com/o/c7727675-dcae-4751-8582-7ecaae39a80f/projects/p/671b3491-fa3f-40a4-b835-4538c759fcd3/r/00000000-0000-0000-9214-68f9929d82c3?poll=true
- **Frozen summary:** [`303942fc-0ece-4c5a-a30b-7a018f1194d8/summary.json`](303942fc-0ece-4c5a-a30b-7a018f1194d8/summary.json). The raw ledger stayed in the ignored `tmp/lab-ledgers/`.

This Run does not exercise a deadline cancel; the cancel paths are covered by `tests/test_899_cross_thread_cancel.py` on real sockets. There is no Observer soak or `/metrics` capture for this change: the Observer part is the cut path only, covered by that test and the measurement above.
