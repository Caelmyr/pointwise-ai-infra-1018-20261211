from horizonfeed.cohorts.contracts import Query
from horizonfeed.cohorts.service import assemble, group_units, lag_table, observations
from trace_case import TraceCase, rows


class TestCohorts(TraceCase):
    def test_half_open_start_range(self):
        exactly_stop = self.payload(trace="later", start=101, receipt=102)
        self.source.collect(self.messages + [exactly_stop])
        output = assemble(self.source, self.query)
        self.assertEqual(
            [member.attempt.origin.trace for member in output.members], ["a", "b", "c"]
        )

    def test_valid_finish_attaches_original_identity(self):
        self.source.collect(self.messages)
        first = assemble(self.source, self.query).members[0]
        self.assertEqual(first.end.code, "ok")
        self.assertEqual(first.elapsed, 4)
        self.assertEqual(first.target, 110)

    def test_terminal_from_wrong_epoch_appears_as_unattached(self):
        self.source.collect(self.messages + [self.payload(3, epoch="former")])
        report = observations(assemble(self.source, self.query))
        self.assertEqual(report["matched_terminal"], 1)
        self.assertEqual(report["unattached_terminal"], {"ok": 1})

    def test_open_shard_is_reported_separately(self):
        self.source.collect(rows("partial-prefix"))
        report = observations(assemble(self.source, self.query))
        (gap,) = report["incomplete_sources"]
        self.assertEqual(gap["covered"], 106)
        self.assertEqual(gap["shard"], "e")
        self.assertEqual(gap["need_through"], 110)

    def test_request_units_are_conserved(self):
        self.source.collect(
            [self.payload(units=5), self.payload(1, units=2, family="other")]
        )
        self.assertEqual(
            group_units(assemble(self.source, self.query)), {"chat": 5, "other": 2}
        )
        alternate = Query("test", 100, 101, 10, 112, ("other",))
        self.assertEqual(group_units(assemble(self.source, alternate)), {"other": 2})

    def test_no_terminal_has_null_latency(self):
        self.source.collect(self.messages)
        output = lag_table(assemble(self.source, self.query))
        self.assertEqual(output[0]["observed_duration"], 4)
        self.assertIsNone(output[1]["observed_duration"])
        self.assertIsNone(output[1]["terminal_delay"])
