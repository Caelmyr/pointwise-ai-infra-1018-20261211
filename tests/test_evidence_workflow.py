"""End-to-end evidence-aware training workflow regression tests.

Covers the two-spool operator scenario from the handoff brief:

* a complete collection prefix trains normally on the [112, 124) section;
* a partial prefix leaves one attempt explicitly undecided, and the section
  is either trained with the available evidence or held until the catch-up
  records arrive;
* two identically-labelled frozen batches cannot borrow one approval;
* restarts and replays read back the same consumed samples and balance.
"""

from horizonfeed.cohorts.contracts import Query
from horizonfeed.labels.service import fetch, inspect, stage
from horizonfeed.spool.service import Spool
from horizonfeed.trainer.contracts import Allocation, Approval, Launch
from horizonfeed.trainer.service import Allocated, Trainer, Unapproved
from trace_case import TraceCase, read, rows

SLOT = Allocation("slot-early", 112, 124, 2)


def label_map(view):
    return {tuple(row["key"]): row["outcome"] for row in view["labels"]}


def undecided_map(view):
    return {tuple(row["key"]): row for row in view["undecided"]}


class CompletePrefixFlow(TraceCase):
    def setUp(self):
        super().setUp()
        self.source.collect(rows("complete-prefix"))
        self.worker = Trainer(self.source)
        self.worker.reserve(SLOT)

    def test_scan_stage_start_on_fully_observed_prefix(self):
        view = inspect(self.source, self.query)
        self.assertEqual(
            label_map(view),
            {
                ("a", "w", "now", 1): 1,
                ("b", "w", "now", 1): 0,
                ("c", "e", "now", 1): 0,
            },
        )
        self.assertEqual(view["undecided"], [])
        frozen = stage(self.source, "nightly", self.query)
        self.assertEqual(frozen["decided"], 3)
        self.worker.approve(Approval("slot-early", "nightly"))
        receipt = self.worker.launch(Launch("slot-early", "nightly", 112))
        self.assertEqual(len(receipt["examples"]), 3)
        self.assertEqual(receipt["started"], 112)
        self.assertEqual(receipt["unit_time"], 2)
        self.assertEqual(receipt["training_ends"], 118)
        self.assertEqual(receipt["allocation_ends"], 124)
        self.assertEqual(receipt["verify_ticks"], 6)
        self.assertEqual(receipt["verify_examples"], 3)
        status = self.worker.status("slot-early")
        self.assertEqual(status["approval"]["batch"], "nightly")
        self.assertEqual(status["launch"], receipt)

    def test_restart_and_replay_read_back_same_receipt(self):
        stage(self.source, "nightly", self.query)
        self.worker.approve(Approval("slot-early", "nightly"))
        first = self.worker.launch(Launch("slot-early", "nightly", 112))
        # repeated deliveries must not mutate frozen evidence
        self.source.collect(rows("complete-prefix")[::-1])
        reopened = Trainer(Spool(self.db))
        self.assertEqual(reopened.status("slot-early")["launch"], first)
        self.assertEqual(
            reopened.launch(Launch("slot-early", "nightly", 112)), first
        )
        with self.assertRaises(Allocated):
            reopened.launch(Launch("slot-early", "nightly", 113))


class PartialPrefixFlow(TraceCase):
    def setUp(self):
        super().setUp()
        self.later_query = Query.read(read("later"))

    def test_partial_scan_exposes_watermark_and_missing_range(self):
        self.source.collect(rows("partial-prefix"))
        view = inspect(self.source, self.query)
        self.assertEqual(
            label_map(view),
            {("a", "w", "now", 1): 1, ("b", "w", "now", 1): 0},
        )
        open_item = undecided_map(view)[("c", "e", "now", 1)]
        self.assertEqual(open_item["sealed_through"], 106)
        self.assertEqual(open_item["missing_from"], 107)
        self.assertEqual(open_item["missing_through"], 110)
        # the east "old" generation seal at 110 cannot close the "now" gap
        self.assertEqual(view["evidence"], {
            "decided": 2,
            "undecided": 1,
            "excluded_units": 2,
        })

    def test_train_now_strategy_delivers_launchable_batch_and_balance(self):
        self.source.collect(rows("partial-prefix"))
        worker = Trainer(self.source)
        worker.reserve(SLOT)
        frozen = stage(self.source, "available", self.query)
        self.assertEqual((frozen["decided"], frozen["undecided"]), (2, 1))
        batch = fetch(self.source, "available")
        self.assertEqual(
            [row.key for row in batch.examples],
            [("a", "w", "now", 1), ("b", "w", "now", 1)],
        )
        self.assertEqual(
            [row.key for row in batch.undecided], [("c", "e", "now", 1)]
        )
        worker.approve(Approval("slot-early", "available"))
        plan = worker.budget("slot-early", "available", 112)
        self.assertEqual(plan["example_count"], 2)
        self.assertEqual(plan["undecided"], 1)
        self.assertEqual(plan["training_ticks"], 4)
        self.assertEqual(plan["latest"], 120)
        self.assertTrue(plan["can_fit"])
        receipt = worker.launch(Launch("slot-early", "available", 112))
        self.assertEqual(receipt["example_count"], 2)
        self.assertEqual(receipt["training_ends"], 116)
        self.assertEqual(receipt["verify_ticks"], 8)
        self.assertEqual(receipt["verify_examples"], 4)
        # undecided sample never entered the training payload
        self.assertNotIn(
            ("c", "e", "now", 1),
            {tuple(row["key"]) for row in receipt["examples"]},
        )

    def test_wait_strategy_trains_after_catchup_within_same_section(self):
        self.source.collect(rows("partial-prefix"))
        early = stage(self.source, "early-batch", self.query)
        self.assertEqual(early["undecided"], 1)
        # catch-up arrives; the 118 cutoff now sees the terminal and seal
        self.source.collect(rows("east-catchup"))
        view = inspect(self.source, self.later_query)
        self.assertEqual(view["undecided"], [])
        self.assertEqual(
            label_map(view),
            {
                ("a", "w", "now", 1): 1,
                ("b", "w", "now", 1): 0,
                ("c", "e", "now", 1): 1,
            },
        )
        worker = Trainer(self.source)
        worker.reserve(SLOT)
        stage(self.source, "complete-batch", self.later_query)
        worker.approve(Approval("slot-early", "complete-batch"))
        receipt = worker.launch(Launch("slot-early", "complete-batch", 118))
        self.assertEqual(receipt["example_count"], 3)
        self.assertEqual([row["outcome"] for row in receipt["examples"]], [1, 0, 1])
        self.assertEqual(receipt["training_ends"], 124)
        self.assertEqual(receipt["verify_ticks"], 0)
        self.assertEqual(receipt["verify_examples"], 0)
        # restart reads back the exact consumed samples and zero balance
        reopened = Trainer(Spool(self.db))
        self.assertEqual(reopened.status("slot-early")["launch"], receipt)

    def test_late_records_under_old_cutoff_leave_evidence_untouched(self):
        self.source.collect(rows("partial-prefix") + rows("east-catchup"))
        before = inspect(self.source, self.query)
        self.assertEqual(
            set(label_map(before)),
            {("a", "w", "now", 1), ("b", "w", "now", 1)},
        )
        self.assertEqual(
            list(undecided_map(before)), [("c", "e", "now", 1)]
        )
        # collecting the same envelopes again changes nothing
        self.source.collect(rows("east-catchup"))
        again = inspect(self.source, self.query)
        self.assertEqual(label_map(again), label_map(before))
        self.assertEqual(
            [row["key"] for row in again["undecided"]],
            [row["key"] for row in before["undecided"]],
        )


class ApprovalIsolation(TraceCase):
    def setUp(self):
        super().setUp()
        self.source.collect(rows("partial-prefix") + rows("east-catchup"))
        self.later_query = Query.read(read("later"))
        stage(self.source, "chosen", self.later_query)
        stage(self.source, "alternate", self.later_query)
        self.worker = Trainer(self.source)
        self.worker.reserve(SLOT)

    def test_identical_label_batches_hold_distinct_frozen_identities(self):
        chosen = fetch(self.source, "chosen")
        alternate = fetch(self.source, "alternate")
        self.assertEqual(
            [row.record() for row in chosen.examples],
            [row.record() for row in alternate.examples],
        )
        self.assertNotEqual(
            self.worker.describe_batch("chosen")["digest"],
            self.worker.describe_batch("alternate")["digest"],
        )
        self.assertEqual(
            [row.outcome for row in chosen.examples], [1, 0, 1]
        )

    def test_unapproved_batch_cannot_start_and_section_stays_open(self):
        self.worker.approve(Approval("slot-early", "chosen"))
        with self.assertRaises(Unapproved):
            self.worker.launch(Launch("slot-early", "alternate", 118))
        status = self.worker.status("slot-early")
        self.assertIsNone(status["launch"])
        self.assertEqual(status["approval"]["batch"], "chosen")
        # the rejected attempt still leaves the section to its approved batch
        receipt = self.worker.launch(Launch("slot-early", "chosen", 118))
        self.assertEqual(receipt["batch"], "chosen")
        self.assertEqual(receipt["example_count"], 3)
        self.assertEqual(receipt["verify_ticks"], 0)
        # a second batch can never be started on the reserved section
        with self.assertRaises(Allocated):
            self.worker.launch(Launch("slot-early", "alternate", 118))

    def test_replay_and_restart_return_original_grant_and_balance(self):
        self.worker.approve(Approval("slot-early", "chosen"))
        receipt = self.worker.launch(Launch("slot-early", "chosen", 118))
        self.source.collect(rows("east-catchup"))
        reopened = Trainer(Spool(self.db))
        status = reopened.status("slot-early")
        self.assertEqual(status["approval"]["batch"], "chosen")
        self.assertEqual(status["launch"], receipt)
        self.assertEqual(
            reopened.launch(Launch("slot-early", "chosen", 118)), receipt
        )
        with self.assertRaises(Allocated):
            reopened.launch(Launch("slot-early", "alternate", 118))
        catalog = {row["key"]: row for row in reopened.allocations()}
        self.assertEqual(catalog["slot-early"]["state"], "claimed")
        self.assertEqual(catalog["slot-early"]["batch"], "chosen")
        self.assertEqual(catalog["slot-early"]["approved_batch"], "chosen")
