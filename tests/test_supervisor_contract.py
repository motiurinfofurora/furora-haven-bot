import pathlib
import unittest
from datetime import datetime, timezone, timedelta
from supervisor import analyze_workflow_runs


class SupervisorReadOnlyTests(unittest.TestCase):
    def setUp(self):
        self.now = datetime(2026, 12, 15, 15, 0, tzinfo=timezone.utc)

    def test_recent_failure_is_flagged(self):
        runs = [{"name": "Generate Furora Haven Video", "status": "completed", "conclusion": "failure",
                 "created_at": (self.now - timedelta(minutes=5)).isoformat(),
                 "run_started_at": (self.now - timedelta(minutes=4)).isoformat(),
                 "updated_at": self.now.isoformat()}]
        result = analyze_workflow_runs(runs, self.now)
        self.assertEqual(len(result["alerts"]), 1)
        self.assertTrue(result["recent_anomaly"])

    def test_long_cancelled_run_is_not_reported_as_confirmed_timeout(self):
        runs = [{"name": "Generate Furora Haven Video", "status": "completed", "conclusion": "cancelled",
                 "created_at": (self.now - timedelta(minutes=21)).isoformat(),
                 "run_started_at": (self.now - timedelta(minutes=20)).isoformat(),
                 "updated_at": self.now.isoformat()}]
        result = analyze_workflow_runs(runs, self.now)
        self.assertIn("timeout is possible", result["alerts"][0])
        self.assertIn("not confirmed", result["alerts"][0])

    def test_stale_active_run_is_flagged(self):
        runs = [{"name": "Publish Furora Haven", "status": "in_progress",
                 "created_at": (self.now - timedelta(minutes=60)).isoformat(),
                 "run_started_at": (self.now - timedelta(minutes=55)).isoformat()}]
        result = analyze_workflow_runs(runs, self.now)
        self.assertTrue(any("still in_progress" in x for x in result["alerts"]))

    def test_recent_success_is_not_flagged(self):
        runs = [{"name": "Generate Furora Haven Video", "status": "completed", "conclusion": "success",
                 "created_at": (self.now - timedelta(minutes=2)).isoformat(),
                 "run_started_at": (self.now - timedelta(minutes=1)).isoformat(),
                 "updated_at": self.now.isoformat()}]
        result = analyze_workflow_runs(runs, self.now)
        self.assertEqual(result["alerts"], [])
        self.assertFalse(result["recent_anomaly"])

    def test_no_mutation_or_publish_capability_is_present(self):
        source = pathlib.Path(__file__).resolve().parents[1].joinpath("supervisor.py").read_text(encoding="utf-8")
        for forbidden in ("rerun_workflow", "dispatches", "update_cell(", "append_row(", "publish_video("):
            self.assertNotIn(forbidden, source)


if __name__ == "__main__":
    unittest.main()
