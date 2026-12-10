import csv
from io import StringIO
import json

from horizonfeed.cohorts.contracts import Query
from horizonfeed.gate.service import API
from horizonfeed.labels.service import export_batch, fetch, inspect, stage
from horizonfeed.trainer.contracts import Approval, Launch
from horizonfeed.trainer.service import Trainer
from trace_case import TraceCase, read, rows


class TestTrainingWorkflow(TraceCase):
    def send(self, route, data):
        result = API(self.source).handle("POST", route, json.dumps(data).encode())
        self.assertEqual(result.code, 200, result.content)
        return result.content

    def test_diff_uses_actual_later_receipt_watermark(self):
        self.source.collect(rows("partial-prefix") + rows("east-catchup"))
        request = {
            "before": self.query.record(),
            "after": Query.read(read("later")).record(),
        }
        change = self.send("/scan/diff", request)
        self.assertEqual(change["new_members"], [])
        (updated,) = change["updated_members"]
        self.assertEqual(updated["attempt"], ["c", "e", "now", 1])
        self.assertIsNone(updated["first_terminal_at"])
        self.assertEqual(updated["second_terminal_at"], 116)
        self.assertEqual(change["source_advances"][0]["change"], 4)

    def test_allocation_catalog_moves_from_open_to_claimed(self):
        self.source.collect(self.messages)
        worker = Trainer(self.source)
        worker.reserve(self.slot)
        self.assertEqual(worker.allocations()[0]["state"], "open")
        stage(self.source, "test-name", self.query)
        worker.approve(Approval("slot-early", "test-name"))
        self.assertEqual(worker.allocations()[0]["state"], "approved")
        worker.launch(Launch("slot-early", "test-name", 112))
        status = API(self.source).handle("GET", "/training/allocations").content
        self.assertEqual(status["allocations"][0]["state"], "claimed")
        self.assertEqual(status["allocations"][0]["batch"], "test-name")

    def test_launch_example_is_bound_to_train_batch_digest(self):
        self.source.collect(self.messages)
        worker = Trainer(self.source)
        worker.reserve(self.slot)
        batch = stage(self.source, "training", self.query)
        worker.approve(Approval("slot-early", "training"))
        worker.launch(Launch("slot-early", "training", 112))
        result = self.send(
            "/training/example", {"key": "slot-early", "trace": "a", "attempt": 1}
        )
        self.assertEqual(result["batch_digest"], batch["digest"])
        self.assertEqual(result["matches"][0]["outcome"], 1)
        self.assertEqual(result["matches"][0]["units"], 2)

    def test_stage_csv_uses_stable_identity_order(self):
        self.source.collect(self.messages[::-1])
        stage(self.source, "snapshot", self.query)
        output = StringIO()
        export_batch(fetch(self.source, "snapshot"), output)
        payload = list(csv.DictReader(StringIO(output.getvalue())))
        self.assertEqual([row["request"] for row in payload], ["a", "b", "c"])
        self.assertEqual([row["completion"] for row in payload], ["1", "0", "0"])
        self.assertTrue(all(row["batch"] == "snapshot" for row in payload))

    def test_unit_mix_matches_exact_active_unit_count(self):
        self.source.collect(
            [
                self.payload(units=5),
                self.payload(1),
                self.payload(3),
                *self.messages[4:],
            ]
        )
        stage(self.source, "snapshot", self.query)
        result = self.send("/training/family", {"batch": "snapshot", "family": "chat"})
        self.assertEqual(
            result["weights"],
            {
                "positive_units": 5,
                "negative_units": 2,
                "unit_fraction": {"numerator": 5, "denominator": 7},
            },
        )

    def test_report_tracks_extent_of_sealed_sources(self):
        self.source.collect(rows("partial-prefix"))
        view = self.send("/scan", self.query.record())
        (margin,) = [
            item for item in view["catalog"]["source_margin"] if item["shard"] == "e"
        ]
        self.assertEqual(margin["ticks_without_seal"], 4)
        self.assertIsNone(margin["sealed_ticks_remaining"])
        self.assertEqual(len(view["catalog"]["catalog"]), 3)
