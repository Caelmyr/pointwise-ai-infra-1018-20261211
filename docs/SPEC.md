# Training spool interfaces

`collect` takes JSON Lines with `type` and `item`. A `start` or `end` has an attempt identity consisting of `trace`, `shard`, `epoch` and `attempt`. Starts include `start`, `receipt`, `family` and `units`. Ends include `event`, `receipt` and terminal `code` (`ok`, `aborted`, `failed`). A `seal` contains `shard`, `epoch`, `sequence`, `covered` and `receipt`. It records a source's inclusive event-time prefix. Source updates may arrive in a different order from their sequence numbers.

Scan with `cohort`, `begin`, `until`, `horizon`, `cutoff` and optional `families`. Cohorts use `[begin, until)` for starts. A record is visible when its receipt is strictly before `cutoff`. The `scan` response includes the two-way completion labels, source coverage, transit extents and class mix. An attempt reaches the horizon at its start plus `horizon`.

A compute allocation has `key`, `starts`, `stops`, `unit_time` and optional `minimum` examples. `stage` stores a named batch for a scan's exact query. `start` accepts allocation `key`, `batch` and start `at`. The launch receipt includes the exact samples and `verify_ticks` remaining.

| Method and path | Request |
|---|---|
| GET /healthz | empty |
| GET /routes | empty |
| GET /spool | empty |
| POST /collect | array of trace envelopes |
| POST /scan | query |
| POST /training/stage | batch and query |
| POST /training/reserve | allocation |
| POST /training/start | key, batch and at |
| POST /training/status | key |
| POST /training/batch | batch |
| POST /training/budget | key, batch and earliest |

`POST /scan/diff` accepts `before` and `after` queries and reports changed receipt and coverage information. `GET /training/allocations` shows the active reservation catalog. Post `key`, `trace` and `attempt` to `/training/example` for the exact matching payload in a launched batch. `/training/family` accepts `batch` and `family` to show class and unit proportions. `export` outputs a staged batch as CSV.

The CLI also exposes `list-slots`, `budget ALLOCATION BATCH EARLIEST`, `compare-prefixes EARLIER LATER`, and `compare-batches FIRST SECOND` for operator reconciliation.
