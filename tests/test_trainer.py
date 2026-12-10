from horizonfeed.labels.service import stage
from horizonfeed.spool.service import Spool
from horizonfeed.trainer.contracts import Approval, Launch
from horizonfeed.trainer.service import Allocated, Trainer, Unapproved
from trace_case import TraceCase, rows


class TestTrainer(TraceCase):
    def setUp(self):
        super().setUp()
        self.source.collect(self.messages)
        self.worker = Trainer(self.source)
        self.worker.reserve(self.slot)
        stage(self.source, "task", self.query)
        self.worker.approve(Approval("slot-early", "task"))

    def test_restarting_cannot_change_original_allocation(self):
        ticket = self.worker.launch(Launch("slot-early", "task", 112))
        reopened = Trainer(Spool(self.db))
        self.assertEqual(reopened.status("slot-early")["launch"], ticket)
        self.assertEqual(reopened.launch(Launch("slot-early", "task", 112)), ticket)
        with self.assertRaises(Allocated):
            reopened.launch(Launch("slot-early", "task", 113))

    def test_failure_to_fit_does_not_claim_allocation(self):
        with self.assertRaisesRegex(ValueError, "exceeds remaining"):
            self.worker.launch(Launch("slot-early", "task", 119))
        self.assertIsNone(self.worker.status("slot-early")["launch"])

    def test_budget_includes_explicit_validation_remainder(self):
        earlier = self.worker.launch(Launch("slot-early", "task", 112))
        self.assertEqual(earlier["training_ends"], 118)
        self.assertEqual(earlier["verify_ticks"], 6)
        self.assertEqual(len(earlier["examples"]), 3)

    def test_late_telemetry_cannot_mutate_launched_payload(self):
        ticket = self.worker.launch(Launch("slot-early", "task", 112))
        self.source.collect(rows("east-catchup"))
        self.assertEqual(self.worker.status("slot-early")["launch"], ticket)
        self.assertEqual(
            self.worker.describe_batch("task")["digest"], ticket["batch_digest"]
        )

    def test_slice_cannot_launch_using_future_receipt_cutoff(self):
        from horizonfeed.cohorts.contracts import Query
        from horizonfeed.trainer.contracts import Allocation

        self.worker.reserve(
            Allocation("slot-future", 112, 124, 2)
        )
        stage(self.source, "future", Query("night", 100, 101, 10, 118))
        self.worker.approve(Approval("slot-future", "future"))
        with self.assertRaisesRegex(ValueError, "future receipt"):
            self.worker.launch(Launch("slot-future", "future", 112))

    def test_unapproved_launch_fails_without_consuming_allocation(self):
        stage(self.source, "other", self.query)
        with self.assertRaises(Unapproved):
            self.worker.launch(Launch("slot-early", "other", 112))
        self.assertIsNone(self.worker.status("slot-early")["launch"])
        # the section remains available to the approved batch
        ticket = self.worker.launch(Launch("slot-early", "task", 112))
        self.assertEqual(ticket["batch"], "task")

    def test_approval_cannot_be_borrowed_across_batches(self):
        from horizonfeed.trainer.service import Allocated as ApprovedElsewhere

        stage(self.source, "other", self.query)
        with self.assertRaises(ApprovedElsewhere):
            self.worker.approve(Approval("slot-early", "other"))
        grant = self.worker.status("slot-early")["approval"]
        self.assertEqual(grant["batch"], "task")

    def test_exact_capacity_includes_final_tick(self):
        ticket = self.worker.launch(Launch("slot-early", "task", 118))
        self.assertEqual(ticket["training_ends"], 124)
        self.assertEqual(ticket["verify_ticks"], 0)

    def test_budget_reports_decided_count_and_undecided_exclusion(self):
        plan = self.worker.budget("slot-early", "task", 112)
        self.assertEqual(plan["example_count"], 3)
        self.assertEqual(plan["undecided"], 0)
        self.assertEqual(plan["unit_time"], 2)
        self.assertEqual(plan["training_ticks"], 6)
        self.assertEqual(plan["earliest"], 112)
        self.assertEqual(plan["latest"], 118)
        self.assertTrue(plan["can_fit"])
