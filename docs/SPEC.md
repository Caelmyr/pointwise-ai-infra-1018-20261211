# Training spool interfaces

`collect` takes JSON Lines with `type` and `item`. A `start` or `end` has an attempt identity consisting of `trace`, `shard`, `epoch` and `attempt`. Starts include `start`, `receipt`, `family` and `units`. Ends include `event`, `receipt` and terminal `code` (`ok`, `aborted`, `failed`). A `seal` contains `shard`, `epoch`, `sequence`, `covered` and `receipt`. It records a source's inclusive event-time prefix. Source updates may arrive in a different order from their sequence numbers.

Scan with `cohort`, `begin`, `until`, `horizon`, `cutoff` and optional `families`. Cohorts use `[begin, until)` for starts. A record is visible when its receipt is strictly before `cutoff`. The `scan` response includes the two-way completion labels, source coverage, transit extents and class mix. An attempt reaches the horizon at its start plus `horizon`; a terminal whose event equals that horizon is still on time.

Labels only consume definite observation. A binary result is emitted when the exact attempt has a visible terminal, or when the attempt has no terminal but the same shard and producer epoch has sealed its inclusive event-time prefix through the horizon. A terminal from another attempt, a seal from another producer epoch, or a record arriving after the cutoff cannot supply that evidence. Attempts without support stay out of `labels` and appear under `undecided`, each carrying the current `sealed_through` water level (null when no seal is visible) and the still-open range `[missing_from, missing_through]` ending at the horizon; `evidence` reports decided and undecided counts and the excluded units.

A compute allocation has `key`, `starts`, `stops`, `unit_time` and optional `minimum` examples. `stage` stores a named batch for a scan's exact query; the frozen batch keeps its evidence-backed `examples` and the `undecided` entries for audit, and only the examples can be trained. `reserve` records the allocation. `approve` binds an operator decision to the allocation key, the exact batch name and the batch's frozen digest; two batches with identical labels still hold distinct identities and cannot borrow an approval. `start` accepts allocation `key`, `batch` and start `at`, fails without a matching approval while leaving the section open, and allows exactly one real launch per allocation. The launch receipt fixes the batch digest, examples and start time, records `unit_time`, and reports `training_ends`, `verify_ticks` and the `verify_examples` balance remaining for validation.

| Method and path | Request |
|---|---|
| GET /healthz | empty |
| GET /routes | empty |
| GET /spool | empty |
| POST /collect | array of trace envelopes |
| POST /scan | query |
| POST /training/stage | batch and query |
| POST /training/reserve | allocation |
| POST /training/approve | key and batch |
| POST /training/start | key, batch and at |
| POST /training/status | key |
| POST /training/batch | batch |
| POST /training/budget | key, batch and earliest |

`POST /scan/diff` accepts `before` and `after` queries and reports changed receipt and coverage information. `GET /training/allocations` shows the active reservation catalog. Post `key`, `trace` and `attempt` to `/training/example` for the exact matching payload in a launched batch. `/training/family` accepts `batch` and `family` to show class and unit proportions. `export` outputs a staged batch as CSV.

The CLI also exposes `list-slots`, `budget ALLOCATION BATCH EARLIEST`, `compare-prefixes EARLIER LATER`, and `compare-batches FIRST SECOND` for operator reconciliation.
