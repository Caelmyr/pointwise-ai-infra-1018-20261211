from horizonfeed.watermarks.contracts import Seal, Source
from horizonfeed.watermarks.service import Coverage, SealConflict, reconcile
from trace_case import TraceCase


class TestWatermarks(TraceCase):
    def mark(self, covered=110, receipt=111, sequence=1, epoch="now"):
        return Seal(Source("e", epoch), covered, receipt, sequence)

    def test_future_seal_does_not_leak_into_history(self):
        request = self.mark(106)
        arrived_at_cutoff = self.mark(110, 112, 2)
        selected = Coverage([request, arrived_at_cutoff], 112)
        self.assertEqual(selected.through(Source("e", "now")), 106)
        self.assertEqual(len(selected.report()), 1)

    def test_previous_epoch_cannot_close_current_gap(self):
        selection = Coverage([self.mark(106), self.mark(epoch="old")], 112)
        (result,) = selection.gaps({Source("e", "now"): 110})
        self.assertEqual(
            result.report(),
            {"shard": "e", "epoch": "now", "covered": 106, "need_through": 110},
        )

    def test_sequence_replay_conflict_is_error(self):
        with self.assertRaises(SealConflict):
            reconcile(self.mark(106), self.mark(107))

    def test_sparse_sequences_keep_highest_valid_seal(self):
        source = Source("e", "now")
        advance = self.mark(110, 115, 8)
        first = self.mark(104)
        forwards = Coverage([first, advance], 118)
        backwards = Coverage([advance, first], 118)
        self.assertEqual(forwards.report(), backwards.report())
        self.assertEqual(forwards.through(source), 110)
        self.assertEqual(forwards.audit("e", "now")[0]["coverage_delta"], 6)

    def test_regression_is_not_hidden_in_maximum(self):
        with self.assertRaisesRegex(ValueError, "regressed"):
            Coverage([self.mark(110), self.mark(106, 116, 2)], 118)

    def test_no_visible_seal_reports_explicit_gap(self):
        source = Source("e", "now")
        (result,) = Coverage([], 112).gaps({source: 100})
        self.assertIsNone(result.coverage)
        self.assertEqual(result.target, 100)
