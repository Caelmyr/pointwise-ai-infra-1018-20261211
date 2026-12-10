# Trace collection and trainer handoff

Starts and terminal records are stored using their complete attempt identity. Source progress follows a separate `(shard, epoch, sequence)` chain. The spool deduplicates before storing and reads the visible event and watermark prefixes from one database snapshot.

A cohort selects starts in a half-open event window under an exclusive transport cutoff. Terminal events only attach to the matching attempt and cannot precede its start. The cohort attaches source coverage, transport lags and group totals to the scan. The terminal-label projection produces examples in stable attempt order.

Staging persists the exact cohort scan inputs and example payload. The trainer takes a named staged package and durable allocation in one transaction. Any later check reads the stored receipt. A retried launch uses the same batch, start time and examples. The part of the allocation after training is available to validation.
