from horizonfeed.labels.contracts import Example, Mix, TrainBatch
from horizonfeed.labels.service import compare, distribution, fetch, inspect, stage
from trace_case import TraceCase, rows


class TestLabels(TraceCase):
    def test_fully_sealed_normal_labels_enter_stage(self):
        self.source.collect(self.messages)
        issued = stage(self.source, "full", self.query)
        full = fetch(self.source, "full")
        self.assertEqual([row.outcome for row in full.examples], [1, 0, 0])
        self.assertEqual(
            issued["combined"]["positive_rate"], {"numerator": 1, "denominator": 3}
        )

    def test_horizon_endpoint_is_on_time(self):
        self.source.collect([self.payload(), self.payload(3, event=110, receipt=111)])
        result = inspect(self.source, self.query)
        self.assertEqual(result["labels"][0]["outcome"], 1)

    def test_observed_failed_terminal_stays_negative(self):
        self.source.collect([self.payload(), self.payload(3, code="failed")])
        result = inspect(self.source, self.query)
        self.assertEqual(result["labels"][0]["outcome"], 0)

    def test_empty_label_stream_has_no_positive_rate(self):
        mix = distribution(())
        self.assertIsNone(mix["combined"]["positive_rate"])
        self.assertEqual(mix["combined"]["count"], 0)
        self.assertEqual(mix["families"], {})

    def test_batch_change_reports_modified_attempt_field(self):
        a = Example(("a", "w", "now", 1), "chat", 4, 1)
        b = Example(("a", "w", "now", 1), "chat", 4, 0)
        first = TrainBatch("first", {}, (a,))
        second = TrainBatch("second", {}, (b,))
        (change,) = compare(second, first)["changed"]
        self.assertEqual(change["old"]["outcome"], 1)
        self.assertEqual(change["new"]["outcome"], 0)

    def test_term_arrival_after_cutoff_has_no_effect_on_complete_baseline(self):
        self.source.collect(self.messages + rows("east-catchup"))
        result = inspect(self.source, self.query)
        self.assertEqual(result["collection"]["matched_terminal"], 1)
        self.assertEqual(result["distribution"]["combined"]["units"], 6)
