from horizonfeed.labels.contracts import Example, Mix, TrainBatch, Undecided
from horizonfeed.labels.service import (
    compare,
    distribution,
    evidence_verdicts,
    fetch,
    inspect,
    stage,
)
from horizonfeed.cohorts.service import assemble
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

    def test_unsealed_prefix_stays_undecided_with_watermark_and_gap(self):
        self.source.collect(rows("partial-prefix"))
        result = inspect(self.source, self.query)
        decided = {tuple(row["key"]): row["outcome"] for row in result["labels"]}
        self.assertEqual(decided, {
            ("a", "w", "now", 1): 1,
            ("b", "w", "now", 1): 0,
        })
        (open_item,) = result["undecided"]
        self.assertEqual(open_item["key"], ["c", "e", "now", 1])
        self.assertEqual(open_item["sealed_through"], 106)
        self.assertEqual(open_item["missing_from"], 107)
        self.assertEqual(open_item["missing_through"], 110)
        self.assertEqual(result["evidence"], {
            "decided": 2,
            "undecided": 1,
            "excluded_units": 2,
        })

    def test_old_epoch_seal_cannot_decide_current_epoch_attempt(self):
        # east "old" covers 110 but c lives in epoch "now", whose seal stops
        # at 106; the old-generation seal must not supply the negative label.
        self.source.collect(rows("partial-prefix"))
        examples, undecided = evidence_verdicts(assemble(self.source, self.query))
        self.assertEqual(
            [row.key for row in examples],
            [("a", "w", "now", 1), ("b", "w", "now", 1)],
        )
        self.assertEqual([row.key for row in undecided], [("c", "e", "now", 1)])

    def test_staged_batch_excludes_undecided_samples_from_training(self):
        self.source.collect(rows("partial-prefix"))
        issued = stage(self.source, "partial", self.query)
        self.assertEqual(issued["decided"], 2)
        self.assertEqual(issued["undecided"], 1)
        batch = fetch(self.source, "partial")
        self.assertEqual(
            [row.key for row in batch.examples],
            [("a", "w", "now", 1), ("b", "w", "now", 1)],
        )
        self.assertEqual(
            [row.key for row in batch.undecided], [("c", "e", "now", 1)]
        )

    def test_late_terminal_decides_previously_open_attempt(self):
        from horizonfeed.cohorts.contracts import Query

        self.source.collect(rows("partial-prefix") + rows("east-catchup"))
        later = Query.read(read_later())
        result = inspect(self.source, later)
        decided = {tuple(row["key"]): row["outcome"] for row in result["labels"]}
        self.assertEqual(decided, {
            ("a", "w", "now", 1): 1,
            ("b", "w", "now", 1): 0,
            ("c", "e", "now", 1): 1,
        })
        self.assertEqual(result["undecided"], [])
        self.assertEqual(result["evidence"]["decided"], 3)

    def test_terminal_from_other_attempt_cannot_decide_open_one(self):
        # an end carrying a different attempt number stays unattached and
        # cannot close the original attempt's missing prefix
        self.source.collect(
            rows("partial-prefix") + [self.payload(3, attempt=2, event=104)]
        )
        examples, undecided = evidence_verdicts(assemble(self.source, self.query))
        self.assertEqual(
            [row.key for row in undecided], [("c", "e", "now", 1)]
        )
        self.assertNotIn(("c", "e", "now", 1), [row.key for row in examples])

    def test_undecided_record_validates_missing_range(self):
        with self.assertRaises(ValueError):
            Undecided(
                ("c", "e", "now", 1), "chat", 2, 110, 106, 108, 110
            )
        with self.assertRaises(ValueError):
            Undecided(
                ("c", "e", "now", 1), "chat", 2, 110, None, 1, 110
            )

    def test_source_without_any_seal_reports_open_ended_missing_range(self):
        # drop every seal: the water level is unknown and the whole horizon
        # prefix through the target is missing evidence
        self.source.collect(self.messages[:4])
        result = inspect(self.source, self.query)
        by_key = {tuple(row["key"]): row for row in result["undecided"]}
        for key in (("b", "w", "now", 1), ("c", "e", "now", 1)):
            self.assertIsNone(by_key[key]["sealed_through"])
            self.assertIsNone(by_key[key]["missing_from"])
            self.assertEqual(by_key[key]["missing_through"], 110)
        self.assertEqual(
            [row["key"] for row in result["labels"]],
            [["a", "w", "now", 1]],
        )


def read_later():
    from pathlib import Path
    import json

    path = Path(__file__).resolve().parents[1] / "sample_data" / "later.json"
    return json.loads(path.read_text())
