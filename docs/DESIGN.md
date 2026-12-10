# Trace collection and trainer handoff

Starts and terminal records are stored using their complete attempt identity. Source progress follows a separate `(shard, epoch, sequence)` chain. The spool deduplicates before storing and reads the visible event and watermark prefixes from one database snapshot.

A cohort selects starts in a half-open event window under an exclusive transport cutoff. Terminal events only attach to the matching attempt and cannot precede its start. The cohort attaches source coverage, transport lags and group totals to the scan. The terminal-label projection produces examples in stable attempt order.

A label needs observation behind it. A visible terminal decides the attempt directly (an event at exactly `start + horizon` is on time). Without a terminal, the attempt is negative only when a seal for the same shard and producer epoch covers through the horizon; otherwise it is reported as undecided with its water level and the missing inclusive range, and is excluded from training. Another attempt's terminal, another epoch's seal, replays and post-cutoff arrivals never change the evidence already available.

Staging persists the exact cohort scan inputs, the evidence-backed example payload and the undecided entries. An approval row binds one allocation to one frozen batch name and digest. The trainer takes an approved named staged package and durable allocation in one transaction, refuses an unapproved start without consuming the section, and never allows a second launch on the same section. Any later check reads the stored receipt, including the fixed `unit_time`, consumed samples and validation balance. A retried launch uses the same batch, start time and examples.
