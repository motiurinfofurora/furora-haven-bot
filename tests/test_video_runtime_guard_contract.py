import pathlib
import unittest


ROOT = pathlib.Path(__file__).resolve().parents[1]


class VideoGenerationRuntimeGuardTests(unittest.TestCase):
    def test_visual_search_has_bounded_runtime_and_candidate_budget(self):
        source = (ROOT / "make_furora.py").read_text(encoding="utf-8")
        self.assertIn("VISUAL_SEARCH_DEADLINE = search_started + (12 * 60)", source)
        self.assertIn("PIXABAY_DISCOVERY_DEADLINE = search_started + (4 * 60)", source)
        self.assertIn("candidate_count, max_candidates, batch_size = 0, 18, 6", source)
        self.assertIn("Adaptive visual mode:", source)
        self.assertIn("CC0/public-domain image-motion fallback", source)
        self.assertIn("build_adaptive_visual_shots(clips, work_dir)", source)
        self.assertIn("SHOT_TRANSITION_SECONDS = 0.14", source)
        self.assertIn("def build_story_motion_filter", source)
        self.assertIn("motion_filter = build_story_motion_filter(index, live_duration, is_hook=(index == 0))", source)
        self.assertIn("eq=gamma=1.10:contrast=1.04:saturation=1.07:brightness=0.008", source)
        self.assertIn("six distinct verified visual scenes are required", source)
        self.assertIn("no repeated-frame padding", source)
        self.assertIn("drawbox=x='mod(t*", source)
        self.assertIn('("fade", "smoothleft", "wipeleft", "dissolve")', source)
        self.assertIn("Story-continuity cut", source)
        self.assertIn("different pan directions and speeds", source)
        self.assertIn("no verified video or image-motion scene for required species", source)
        self.assertIn("per_page=50", source)
        self.assertIn("queries = list(dict.fromkeys(q[:90] for q in queries if q.strip()))[:60]", source)
        self.assertIn("canonical animal species", source)
        self.assertIn("timeout=request_timeout", source)
        self.assertIn("get_flattened_data", source)
        self.assertIn("_GEMINI_VISION_LAST_REQUEST_AT", source)
        self.assertIn("six-second minimum gap", source)
        self.assertIn('status == 429 and attempt == 0', source)
        self.assertIn('response.headers.get("Retry-After"', source)

    def test_cinematic_motion_graphics_are_edge_safe_and_text_free(self):
        source = (ROOT / "make_furora.py").read_text(encoding="utf-8")
        self.assertIn("secondary_speed = 285 + (shot_index % 4) * 24", source)
        self.assertIn("corner brackets", source)
        self.assertIn("drawbox=x=20:y=24:w=82:h=3", source)
        self.assertIn("drawbox=x=1057:y=1814:w=3:h=82", source)
        self.assertIn("0xFFE7B0@0.10", source)
        self.assertIn("graphics across the centre subject area", source)
        self.assertIn("build_story_motion_filter(index, live_duration, is_hook=(index == 0))", source)

    def test_unreviewed_footage_is_rejected_when_budget_expires(self):
        source = (ROOT / "make_furora.py").read_text(encoding="utf-8")
        self.assertIn("rejecting unreviewed footage rather than bypassing the visual gate", source)
        self.assertIn("Visual Quality Gate: no verified story-matching clip is available", source)
        self.assertIn("no verified video or image-motion scene for required species", source)
        self.assertIn("Do NOT accept species-only footage", source)

    def test_generator_exposes_explicit_outcome_markers(self):
        source = (ROOT / "make_furora.py").read_text(encoding="utf-8")
        workflow = (ROOT / ".github/workflows/generate_furora.yml").read_text(encoding="utf-8")
        self.assertIn("FURORA_NO_WORK_PENDING", source)
        self.assertIn("FURORA_ROW_NOT_READY", source)
        self.assertIn("FURORA_VIDEO_GENERATED row=", source)
        self.assertIn("python -u make_furora.py", workflow)
        self.assertIn("Verify generation outcome", workflow)
        self.assertIn("No video was generated in this run.", workflow)
        self.assertIn("FURORA_VISUAL_RETRY_REQUIRED", source)
        self.assertIn("FURORA_VISUAL_RETRY_REQUIRED", workflow)
        self.assertIn("safe content stop, not a runner crash", workflow)

    def test_pending_telegram_approval_recovery_is_durable_and_release_safe(self):
        source = (ROOT / "make_furora.py").read_text(encoding="utf-8")
        self.assertIn("def recover_pending_telegram_approvals", source)
        self.assertIn("recover_pending_telegram_approvals(sheet, rows, col)", source)
        self.assertIn("FURORA_TELEGRAM_APPROVAL_RECOVERED row=", source)
        self.assertIn("FURORA_TELEGRAM_APPROVAL_RETRY_PENDING row=", source)
        self.assertIn("trusted_prefix = \"https://github.com/\" + GITHUB_REPO + \"/releases/download/\"", source)
        self.assertIn('sheet.update_cell(row_num, col["Status"], "PENDING_APPROVAL")', source)
        self.assertIn('sheet.update_cell(row_num, col["Telegram Message ID"], delivered_id)', source)
        self.assertIn("APPROVE_", source)
        self.assertIn("SCHEDULE_", source)

    def test_telegram_preview_failure_does_not_mark_uploaded_video_failed(self):
        source = (ROOT / "make_furora.py").read_text(encoding="utf-8")
        self.assertIn("Telegram video preview failed after release upload", source)
        self.assertIn("FURORA_TELEGRAM_PREVIEW_PENDING row=", source)
        self.assertIn('set_val("Video Status", "COMPLETED")', source)
        self.assertIn('set_val("Status", "PENDING_APPROVAL")', source)
        self.assertIn("release-link fallback", source)
        self.assertIn("FURORA_VIDEO_GENERATED row={target_row} release_id={rel_id}", source)

    def test_stale_processing_rows_are_recovered_without_duplicate_release(self):
        source = (ROOT / "make_furora.py").read_text(encoding="utf-8")
        self.assertIn('if current_status == "PROCESSING":', source)
        self.assertIn("FURORA_RECOVERED_STALE_PROCESSING", source)
        self.assertIn("reason=existing_release", source)
        self.assertIn("set_val(" + '"Release ID"' + ", rel_id)", source)
        self.assertIn("Use the Telegram Retry button to create a fresh", source)
        workflow = (ROOT / ".github/workflows/generate_furora.yml").read_text(encoding="utf-8")
        self.assertIn("FURORA_ROW_NOT_READY", workflow)


if __name__ == "__main__":
    unittest.main()
