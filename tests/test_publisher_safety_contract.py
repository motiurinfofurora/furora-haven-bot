import ast
import pathlib
import unittest

ROOT = pathlib.Path(__file__).resolve().parents[1]
PUBLISHER = ROOT / "publish_furora.py"
ENGAGEMENT = ROOT / "engage_furora.py"


class PublisherSafetyContractTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.publisher = PUBLISHER.read_text(encoding="utf-8")
        cls.engagement = ENGAGEMENT.read_text(encoding="utf-8")
        cls.tree = ast.parse(cls.publisher)

    def test_manual_review_state_helper_is_fail_closed(self):
        node = next(
            n for n in self.tree.body
            if isinstance(n, ast.FunctionDef) and n.name == "platform_needs_manual_review"
        )
        namespace = {}
        exec(compile(ast.Module(body=[node], type_ignores=[]), str(PUBLISHER), "exec"), namespace)
        check = namespace["platform_needs_manual_review"]
        for state in ("SUBMITTING", "REVIEW", "UNKNOWN", "ERROR", "NEEDS_REVIEW"):
            with self.subTest(state=state):
                self.assertTrue(check(state))
        for state in ("", "QUEUED", "PUBLISHED", "SCHEDULED", None):
            with self.subTest(state=state):
                self.assertFalse(check(state))

    def test_all_meta_calls_use_configured_graph_version(self):
        self.assertIn('META_GRAPH_API_VERSION = os.environ.get("META_GRAPH_API_VERSION", "v27.0")', self.publisher)
        self.assertIn('META_GRAPH_API_VERSION = os.environ.get("META_GRAPH_API_VERSION", "v27.0")', self.engagement)
        self.assertNotIn("v21.0", self.publisher)
        self.assertNotIn("v21.0", self.engagement)
        self.assertIn("https://graph.facebook.com/{META_GRAPH_API_VERSION}/", self.publisher)
        self.assertIn("https://graph.facebook.com/{META_GRAPH_API_VERSION}/", self.engagement)

    def test_remote_ids_are_saved_as_dedicated_queue_columns(self):
        for column in (
            "YouTube Video ID",
            "Facebook Video ID",
            "Instagram Container ID",
            "YouTube Publish Started At (UTC)",
            "Facebook Publish Started At (UTC)",
            "Instagram Publish Started At (UTC)",
        ):
            with self.subTest(column=column):
                self.assertIn(f'"{column}"', self.publisher)

    def test_submission_intent_is_saved_before_direct_platform_calls(self):
        pairs = (
            ('"YouTube Status": "SUBMITTING"', "platform_url = publish_youtube("),
            ('"Facebook Status": "SUBMITTING"', "platform_url = publish_facebook("),
            ('"Instagram Status": "SUBMITTING"', "platform_url = publish_instagram("),
        )
        for intent, call in pairs:
            with self.subTest(platform=call):
                self.assertLess(self.publisher.index(intent), self.publisher.index(call))

    def test_uncertain_remote_outcomes_are_not_auto_retried(self):
        self.assertIn("REMOTE_PUBLISH_OUTCOME_UNCERTAIN", self.publisher)
        self.assertIn('"Status": "NEEDS_REVIEW"', self.publisher)
        self.assertIn("Automatic retry blocked to prevent duplicate publishing.", self.publisher)
        self.assertIn("manual verification required", self.publisher)
        self.assertIn("remote_submission_started = set()", self.publisher)
        self.assertIn("remote_submission_started | {", self.publisher)

    def test_facebook_ai_generated_flag_is_forwarded_to_meta(self):
        self.assertIn('"is_ai_generated": str(bool(disclose_ai)).lower()', self.publisher)

    def test_existing_tiktok_idempotency_guard_is_preserved(self):
        self.assertIn("if tt_post_id:", self.publisher)
        self.assertIn('if tt_status in {"ERROR", "SUBMITTING"}:', self.publisher)
        self.assertIn('"TikTok Status": "SUBMITTING"', self.publisher)

    def test_meta_media_ids_are_persisted_by_callbacks(self):
        self.assertIn('on_video_created=lambda video_id: update_cells', self.publisher)
        self.assertIn('on_video_created=lambda video_id: update_cells', self.publisher)
        self.assertIn('on_container_created=lambda container_id: update_cells', self.publisher)
        self.assertIn('"Facebook Video ID": video_id', self.publisher)
        self.assertIn('"Instagram Container ID": container_id', self.publisher)

    def test_existing_compliance_and_four_platform_cleanup_contracts_remain(self):
        self.assertIn('if compliance_status != "PASS":', self.publisher)
        self.assertIn('("YouTube Status", "Facebook Status", "Instagram Status", "TikTok Status")', self.publisher)
        self.assertIn("Only four confirmed PUBLISHED statuses permit source Release deletion.", self.publisher)


if __name__ == "__main__":
    unittest.main()
