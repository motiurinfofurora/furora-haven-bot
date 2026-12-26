import ast
import pathlib
import re
import unittest
from typing import List

ROOT = pathlib.Path(__file__).resolve().parents[1]
PYTHON_SOURCE = ROOT / "make_furora.py"
APPS_SCRIPT_SOURCE = ROOT / "apps_script" / "Furora_Haven_Google_Sheets.gs"


class StoryLockContractTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.python_text = PYTHON_SOURCE.read_text(encoding="utf-8")
        cls.apps_text = APPS_SCRIPT_SOURCE.read_text(encoding="utf-8")
        cls.tree = ast.parse(cls.python_text)

    def test_python_generator_parses(self):
        self.assertIsNotNone(self.tree)

    def test_explicit_idea_and_make_errors_bypass_background_alert_deduplication(self):
        self.assertIn('sendFuroraErrorAlert_("Telegram /idea story generation", e, "Command /idea failed; no story was queued.", true)', self.apps_text)
        self.assertIn('sendFuroraErrorAlert_("Telegram /make story generation", e, "Command /make failed; no story was queued. Topic: " + topic, true)', self.apps_text)
        self.assertIn("function sendFuroraErrorAlert_(stage, err, extra, forceForCommand)", self.apps_text)
        self.assertIn("if (!forceForCommand && cache.get(key)) return;", self.apps_text)
        self.assertIn('/idea ব্যর্থ হয়েছে।', self.apps_text)
        self.assertIn('/make ব্যর্থ হয়েছে।', self.apps_text)

    def test_story_quality_recovery_is_validation_only(self):
        nodes = [
            item for item in self.tree.body
            if isinstance(item, ast.FunctionDef)
            and item.name in {"_story_narrative_beats", "recover_story_quality_structure"}
        ]
        namespace = {"re": re, "List": List}
        exec(compile(ast.Module(body=nodes, type_ignores=[]), str(PYTHON_SOURCE), "exec"), namespace)
        script = "A tiny fox taps the glass, then softly, a curious puppy runs closer, and brings the leaf back home."
        before = re.findall(r"\b[\w']+\b", script.lower())
        beats = namespace["recover_story_quality_structure"](script)
        after = re.findall(r"\b[\w']+\b", " ".join(beats).lower())
        self.assertGreaterEqual(len(beats), 3)
        self.assertEqual(before, after)

    def test_story_quality_recovery_does_not_invent_missing_beats(self):
        nodes = [
            item for item in self.tree.body
            if isinstance(item, ast.FunctionDef)
            and item.name in {"_story_narrative_beats", "recover_story_quality_structure"}
        ]
        namespace = {"re": re, "List": List}
        exec(compile(ast.Module(body=nodes, type_ignores=[]), str(PYTHON_SOURCE), "exec"), namespace)
        script = "A tiny fox taps the glass, then the puppy runs closer."
        self.assertLess(len(namespace["recover_story_quality_structure"](script)), 3)

    def test_long_single_sentence_recovers_three_beats_without_changing_words(self):
        nodes = [
            item for item in self.tree.body
            if isinstance(item, ast.FunctionDef)
            and item.name in {"_story_narrative_beats", "recover_story_quality_structure"}
        ]
        namespace = {"re": re, "List": List}
        exec(compile(ast.Module(body=nodes, type_ignores=[]), str(PYTHON_SOURCE), "exec"), namespace)
        script = (
            "A little fox suddenly darts across the garden carrying a bright red ribbon "
            "A curious golden retriever watches from the porch slowly approaching the fox "
            "The fox drops the ribbon beside the dog both animals settle together "
            "in the warm afternoon sunlight"
        )
        beats = namespace["recover_story_quality_structure"](script)
        before = re.findall(r"\b[\w']+\b", script.lower())
        after = re.findall(r"\b[\w']+\b", " ".join(beats).lower())
        self.assertEqual(len(beats), 3)
        self.assertTrue(all(len(re.findall(r"\b[\w']+\b", beat)) >= 8 for beat in beats))
        self.assertEqual(before, after)

    def test_species_discovery_supports_a_wide_range_and_three_animals(self):
        nodes = [
            item for item in self.tree.body
            if isinstance(item, ast.FunctionDef)
            and item.name == "extract_story_animal_keywords"
        ]
        namespace = {"re": re, "List": List}
        exec(compile(ast.Module(body=nodes, type_ignores=[]), str(PYTHON_SOURCE), "exec"), namespace)
        found = namespace["extract_story_animal_keywords"](
            "A tiny otter nudges a turtle, while a fox watches nearby.",
            "Three unlikely animal friends"
        )
        self.assertEqual(found, ["otter", "turtle", "fox"])

    def test_story_visual_search_uses_the_animal_named_in_each_beat(self):
        nodes = [
            item for item in self.tree.body
            if isinstance(item, ast.FunctionDef)
            and item.name in {"extract_story_animal_keywords", "simplify_query_keyword", "extract_story_beat_queries"}
        ]
        namespace = {"re": re, "List": List, "STRICT_BANNED_WORDS": set(), "SOFT_SANITIZE_MAP": {}}
        exec(compile(ast.Module(body=nodes, type_ignores=[]), str(PYTHON_SOURCE), "exec"), namespace)
        queries = namespace["extract_story_beat_queries"](
            "An otter splashes into the pond. The turtle carries a leaf. The fox runs beside them.",
            "otter, turtle, fox"
        )
        self.assertTrue(any(q.startswith("turtle ") for q in queries))
        self.assertTrue(any(q.startswith("fox ") for q in queries))

    def test_multi_species_edit_is_sorted_by_story_beats_not_species_alternation(self):
        self.assertIn("do not alternate species mechanically", self.python_text)
        self.assertIn("chosen.sort(key=lambda p: (beat_index(p), -action_score(p)))", self.python_text)
        self.assertIn("needed=1", self.python_text)


    def test_story_beat_search_builds_compact_pair_and_action_queries(self):
        nodes = [
            item for item in self.tree.body
            if isinstance(item, ast.FunctionDef)
            and item.name in {
                "extract_story_animal_keywords", "simplify_query_keyword",
                "extract_story_beat_queries"
            }
        ]
        namespace = {
            "re": re, "List": List, "STRICT_BANNED_WORDS": set(),
            "SOFT_SANITIZE_MAP": {}
        }
        exec(compile(ast.Module(body=nodes, type_ignores=[]), str(PYTHON_SOURCE), "exec"), namespace)
        queries = namespace["extract_story_beat_queries"](
            "A golden retriever spots a kitten. The dog gently guides the kitten up the porch stairs. They cuddle beside the door.",
            "golden retriever, kitten"
        )
        self.assertTrue(any("dog kitten" in q and "helping" in q for q in queries))
        self.assertTrue(any("dog kitten" in q and "stairs" in q for q in queries))
        self.assertTrue(any("dog kitten" in q and "cuddling" in q for q in queries))

    def test_multi_species_search_prioritizes_pair_interactions(self):
        self.assertIn("dog kitten friendship", self.python_text)
        self.assertIn("pair_text + \" gentle interaction\"", self.python_text)
        self.assertLess(
            self.python_text.index("queries.extend(extract_story_beat_queries"),
            self.python_text.index("per_species = []")
        )

    def test_telegram_retry_replaces_failed_queue_row_with_a_new_story(self):
        retry_block = self.apps_text[
            self.apps_text.index('if (action === "RETRY")'):
            self.apps_text.index('const isApprove = action === "APPROVE"')
        ]
        self.assertIn('enqueueFuroraStoryCore_(retrySeed, false, rowNum)', retry_block)
        self.assertIn("function enqueueFuroraStoryCore_(topicOrIdea, isAutoIdea, replaceRowNum)", self.apps_text)
        self.assertIn('String(sheet.getRange(rowNum, statusCol).getValue()).trim().toUpperCase() !== "ERROR"', self.apps_text)
        self.assertIn('sheet.getRange(rowNum, 1, 1, retryHeaders.length).setValues([values])', self.apps_text)
        self.assertIn("Keep the old story in the archive/avoid-list", self.apps_text)
        self.assertIn("result.rowNum", retry_block)
        self.assertIn('{ row_number: String(rowNum) }', self.apps_text)
        self.assertNotIn("appendStoryRow_(sheet, record)", retry_block)

    def test_pixabay_search_includes_common_stock_actions_and_maps_foraging(self):
        self.assertIn('"grooming"', self.python_text)
        self.assertIn('"playing park"', self.python_text)
        self.assertIn("harvest|harvests|harvesting|pick|picks|picked|picking|collect|collects|collected|collecting", self.python_text)
        nodes = [
            item for item in self.tree.body
            if isinstance(item, ast.FunctionDef)
            and item.name in {"extract_story_animal_keywords", "simplify_query_keyword", "extract_story_beat_queries"}
        ]
        namespace = {"re": re, "List": List, "STRICT_BANNED_WORDS": set(), "SOFT_SANITIZE_MAP": {}}
        exec(compile(ast.Module(body=nodes, type_ignores=[]), str(PYTHON_SOURCE), "exec"), namespace)
        queries = namespace["extract_story_beat_queries"](
            "A golden retriever spots a ripe tomato. The dog picks tomatoes in the garden.",
            "golden retriever, tomato"
        )
        self.assertTrue(any("foraging" in query for query in queries))

    def test_retry_uses_failed_story_as_seed_but_keeps_it_in_originality_archive(self):
        retry_block = self.apps_text[
            self.apps_text.index('if (action === "RETRY")'):
            self.apps_text.index('const isApprove = action === "APPROVE"')
        ]
        self.assertIn('const oldTopic = String(map["Story Topic"]', retry_block)
        self.assertIn('const oldTitle = String(map["Shorts Title"]', retry_block)
        self.assertIn('const oldVoiceover = String(map["Voiceover Script"]', retry_block)
        self.assertIn('enqueueFuroraStoryCore_(retrySeed, false, rowNum)', retry_block)
        self.assertIn("getExistingTopicsAndTitles_(sheet, map)", self.apps_text)
        self.assertIn("RETRY REMAKE REQUEST", retry_block)

    def test_retry_rolls_back_queue_row_if_story_history_save_fails(self):
        self.assertIn("retryBackup = sheet.getRange(rowNum, 1, 1, retryHeaders.length).getValues()[0]", self.apps_text)
        self.assertIn("saveFuroraStoryHistory_(rowNum, story, finalAudit)", self.apps_text)
        self.assertIn("sheet.getRange(rowNum, 1, 1, retryHeaders.length).setValues([retryBackup])", self.apps_text)
        self.assertIn("the original Queue row was restored", self.apps_text)

    def test_visual_review_requires_direct_match_to_immutable_locked_story(self):
        self.assertIn("approved story below is LOCKED and IMMUTABLE", self.python_text)
        self.assertIn("story_match", self.python_text)
        self.assertIn("verdict[\"story_match\"] and verdict[\"story_beat\"] >= 0", self.python_text)
        self.assertIn("verified_beat = meta(path).get(\"story_beat\", -1)", self.python_text)
        self.assertNotIn("The final story will be rewritten to fit the footage", self.python_text)

    def test_main_does_not_regenerate_story_from_footage(self):
        main = next(node for node in self.tree.body if isinstance(node, ast.FunctionDef) and node.name == "main")
        called = {node.func.id for node in ast.walk(main) if isinstance(node, ast.Call) and isinstance(node.func, ast.Name)}
        self.assertNotIn("generate_story_from_verified_footage", called)
        self.assertNotIn("generateFuroraStory_", called)

    def test_story_lock_hash_is_verified_before_render(self):
        self.assertIn("Story Lock SHA256", self.python_text)
        self.assertIn("stored_lock != lock_hash", self.python_text)
        self.assertIn("refusing to render altered content", self.python_text)

    def test_shot_allocator_prioritizes_hook_and_payoff_without_exceeding_sources(self):
        nodes = [
            item for item in self.tree.body
            if isinstance(item, ast.FunctionDef) and item.name == "allocate_story_shot_durations"
        ]
        namespace = {"List": List}
        exec(compile(ast.Module(body=nodes, type_ignores=[]), str(PYTHON_SOURCE), "exec"), namespace)
        allocate = namespace["allocate_story_shot_durations"]
        result = allocate([3.0, 3.0, 3.0], [1.5, 1.0, 1.4], 6.0)
        self.assertAlmostEqual(sum(result), 6.0, places=6)
        self.assertGreater(result[0], result[1])
        self.assertGreater(result[2], result[1])
        self.assertTrue(all(0.8 <= value <= 3.0 for value in result))
        with self.assertRaises(ValueError):
            allocate([0.7, 2.0], [1.0, 1.0], 2.0)

    def test_video_editor_uses_locked_story_beat_order(self):
        self.assertIn("def order_clips_for_retention(clips: List[str], scene_prompts: str", self.python_text)
        self.assertIn("Story-beat edit order", self.python_text)
        self.assertIn("cell_val(\"Action & Visual Prompts\")", self.python_text)

    def test_visual_fingerprints_are_persistent_and_checked(self):
        self.assertIn("Furora_Visual_Fingerprints", self.python_text)
        self.assertIn("is_duplicate_fingerprint", self.python_text)
        self.assertIn("save_video_fingerprints", self.python_text)
        self.assertIn("SOURCE_CLIP", self.python_text)
        self.assertIn("IMAGE_MOTION_SCENE", self.python_text)
        self.assertIn('source_meta.get("license", "")', self.python_text)
        self.assertIn("RENDERED_VIDEO", self.python_text)

    def test_story_prompt_declares_immutable_approved_story(self):
        self.assertIn("immutable story for the video", self.apps_text)
        self.assertIn("must never rewrite or regenerate the story", self.apps_text)

    def test_story_lock_is_created_when_queue_row_is_written(self):
        self.assertIn("function furoraStoryLockHash_(values)", self.apps_text)
        self.assertIn("\"Story Lock SHA256\": storyLock", self.apps_text)
        self.assertIn("const storyLock = furoraStoryLockHash_", self.apps_text)

    def test_python_uses_same_ordered_array_lock_contract(self):
        self.assertIn("lock_values = [cell_val(\"Story ID\")", self.python_text)
        self.assertIn("separators=(\",\", \":\")", self.python_text)


    def test_renderer_enforces_the_same_20_to_24_second_story_runtime(self):
        constants = {
            node.targets[0].id: node.value.value
            for node in self.tree.body
            if isinstance(node, ast.Assign)
            and len(node.targets) == 1
            and isinstance(node.targets[0], ast.Name)
            and node.targets[0].id in {"MIN_SHORT_DURATION", "MAX_SHORT_DURATION"}
            and isinstance(node.value, ast.Constant)
        }
        self.assertEqual(constants.get("MIN_SHORT_DURATION"), 20.0)
        self.assertEqual(constants.get("MAX_SHORT_DURATION"), 24.0)
        self.assertIn("if voice_dur > MAX_SHORT_DURATION - 3.0:", self.python_text)
        self.assertIn("at least three seconds of visual payoff within the 24-second maximum.", self.python_text)
        self.assertIn("at least 20 seconds are required.", self.python_text)

    def test_near_duplicate_requires_multiple_frame_matches(self):
        self.assertIn("matches >= 2", self.python_text)
        self.assertIn("same source clip", self.python_text)

    def test_large_source_segment_plan_is_bounded_and_non_overlapping(self):
        nodes = [
            item for item in self.tree.body
            if isinstance(item, ast.FunctionDef) and item.name == "_plan_source_segments"
        ]
        import math
        import typing
        namespace = {"math": math, "List": List, "Tuple": typing.Tuple}
        exec(compile(ast.Module(body=nodes, type_ignores=[]), str(PYTHON_SOURCE), "exec"), namespace)
        plan = namespace["_plan_source_segments"](18.0, 3)
        self.assertEqual(len(plan), 3)
        self.assertTrue(all(duration <= 5.8 for _, duration in plan))
        for previous, current in zip(plan, plan[1:]):
            self.assertGreaterEqual(current[0], previous[0] + previous[1])
        self.assertEqual(len(namespace["_plan_source_segments"](8.0, 3)), 2)
        self.assertEqual(len(namespace["_plan_source_segments"](2.0, 3)), 1)
        with self.assertRaises(ValueError):
            namespace["_plan_source_segments"](0.5, 3)

    def test_large_footage_limit_replaces_old_80mb_hard_stop(self):
        self.assertIn("250 * 1024 * 1024", self.python_text)
        self.assertNotIn("80 * 1024 * 1024", self.python_text)
        self.assertIn("_extract_vertical_segments(raw, output_prefix, max_segments=3)", self.python_text)
        self.assertIn("rank_story_clips_by_visual_match(", self.python_text)



    def test_commons_fallback_is_integrated_after_pixabay_and_reuses_strict_visual_gate(self):
        self.assertIn("def _commons_search_video_files", self.python_text)
        self.assertIn("def download_commons_story_candidates", self.python_text)
        self.assertIn("Wikimedia Commons CC0/public-domain fallback", self.python_text)
        self.assertIn("rank_story_clips_by_visual_match(\n                commons_candidates", self.python_text)

    def test_pixabay_budget_reserves_time_for_commons_fallback(self):
        self.assertIn("PIXABAY_DISCOVERY_DEADLINE = search_started + (4 * 60)", self.python_text)
        self.assertIn("VISUAL_SEARCH_DEADLINE = search_started + (12 * 60)", self.python_text)
        self.assertIn("if time.monotonic() >= PIXABAY_DISCOVERY_DEADLINE:", self.python_text)
        self.assertIn("reserved Wikimedia Commons CC0/public-domain fallback", self.python_text)
        self.assertIn("max_candidates, batch_size = 0, 18, 6", self.python_text)

    def test_commons_fallback_runs_when_pixabay_has_species_but_too_few_shots(self):
        fallback_start = self.python_text.index("footage_shortfall = len(accepted) < needed")
        fallback_end = self.python_text.index("commons_candidates = download_commons_story_candidates(", fallback_start)
        fallback_block = self.python_text[fallback_start:fallback_end]
        self.assertIn("(missing_species or footage_shortfall)", fallback_block)
        self.assertIn("only \" + str(len(accepted)) + \" verified shots", fallback_block)

    def test_commons_fallback_rejects_non_cc0_and_non_public_domain_licenses(self):
        self.assertIn('label in {"cc0", "cc0 1.0", "public domain", "pd"}', self.python_text)
        self.assertNotIn('"CC BY"', self.python_text)
        self.assertNotIn('"CC BY-SA"', self.python_text)

    def test_commons_fallback_preserves_source_provenance_and_bounded_downloads(self):
        self.assertIn('"page_url": item["page_url"]', self.python_text)
        self.assertIn('"license": item["license"]', self.python_text)
        self.assertIn("250 * 1024 * 1024", self.python_text)
        self.assertIn("FOOTAGE_SOURCE_METADATA", self.python_text)

    def test_commons_api_uses_polite_user_agent_and_rate_limit_backoff(self):
        helper_start = self.python_text.index("def _commons_api_get(")
        helper_end = self.python_text.index("def _commons_search_video_files(", helper_start)
        helper = self.python_text[helper_start:helper_end]
        self.assertIn('"User-Agent": "FuroraHavenBot/1.1', helper)
        self.assertIn('"Api-User-Agent"', helper)
        self.assertIn('"maxlag": "5"', self.python_text)
        self.assertIn("2.5 - (time.monotonic() - _COMMONS_LAST_REQUEST_AT)", helper)
        self.assertIn("response.status_code != 429", helper)
        self.assertIn("Retry-After", helper)
        self.assertIn("3.0 * (2 ** attempt)", helper)

    def test_commons_stops_query_fanout_after_repeated_rate_limit(self):
        block_start = self.python_text.index("def download_commons_story_candidates(")
        block_end = self.python_text.index("def download_safe_animal_clips(", block_start)
        block = self.python_text[block_start:block_end]
        self.assertIn("response.status_code == 429", block)
        self.assertIn("Stopping Commons search after repeated HTTP 429", block)
        self.assertIn("break", block)


    def test_adaptive_edit_accepts_verified_image_motion_without_repeating_stills(self):
        start = self.python_text.index("def build_adaptive_visual_shots(")
        end = self.python_text.index("\ndef allocate_story_shot_durations(", start)
        block = self.python_text[start:end]
        self.assertIn("if len(clips) < MIN_VERIFIED_VISUAL_SCENES", block)
        self.assertIn("selected = clips[:8]", block)
        self.assertIn('source_meta.get("visual_type") == "image_motion"', block)
        self.assertIn("Image-Motion Quality Gate", block)
        self.assertIn("no repeated-frame padding", block)
        self.assertNotIn("adaptive_still_", block)
        self.assertNotIn("adaptive_motion_", block)

    def test_image_motion_fallback_is_licensed_reviewed_and_distinct(self):
        self.assertIn("def _commons_search_image_files(", self.python_text)
        self.assertIn("def _gemini_visual_score_image(", self.python_text)
        self.assertIn("def _render_image_motion_scene(", self.python_text)
        self.assertIn("def download_commons_story_images(", self.python_text)
        self.assertIn('mime not in {"image/jpeg", "image/png", "image/webp"}', self.python_text)
        self.assertIn("if width < 900 or height < 700", self.python_text)
        self.assertIn('verdict["score"] < MIN_VISUAL_MATCH_SCORE', self.python_text)
        self.assertIn('not verdict["story_match"]', self.python_text)
        self.assertIn('"visual_type": "image_motion"', self.python_text)
        self.assertIn("is_duplicate_fingerprint(fingerprint, historical_fingerprints + run_fingerprints)", self.python_text)
        self.assertIn("CC0/public-domain image-motion fallback", self.python_text)
        self.assertIn("No slideshow or repeated-frame padding will be published.", self.python_text)

    def test_live_action_is_preferred_and_image_motion_is_not_mislabeled(self):
        self.assertIn("Live-action remains the preferred tier.", self.python_text)
        self.assertIn("never call these scenes live-action footage", self.python_text)
        self.assertIn("image-motion scenes", self.python_text)
        self.assertIn("live-action scenes", self.python_text)

    def test_story_editor_can_select_up_to_eight_verified_shots(self):
        start = self.python_text.index("def order_clips_for_retention(")
        end = self.python_text.index("\ndef usable_footage_capacity(", start)
        block = self.python_text[start:end]
        self.assertIn("if len(chosen) >= 8:", block)
        self.assertIn("Story-beat edit order", block)

    def test_visual_review_rejects_unreadable_dark_animal_subjects(self):
        self.assertIn("dark silhouette", self.python_text)
        self.assertIn("underexposed animal", self.python_text)
        self.assertIn("face, body, or action cannot be read clearly", self.python_text)
        adaptive_start = self.python_text.index("def build_adaptive_visual_shots(")
        adaptive_end = self.python_text.index("\ndef allocate_story_shot_durations(", adaptive_start)
        adaptive = self.python_text[adaptive_start:adaptive_end]
        self.assertIn("eq=gamma=1.10:contrast=1.04:saturation=1.07:brightness=0.008", adaptive)


if __name__ == "__main__":
    unittest.main()


class LowResolutionEnhancementContractTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.python_text = PYTHON_SOURCE.read_text(encoding="utf-8")

    def test_resolution_aware_enhancement_is_used_for_source_clips(self):
        self.assertIn("def _source_enhancement_filter(video_path: str)", self.python_text)
        self.assertIn("max(width, height) <= 720", self.python_text)
        self.assertIn("hqdn3d=1.2:1.0:3.0:2.4,unsharp=5:5:0.35:3:3:0.15", self.python_text)
        self.assertIn("flags=lanczos", self.python_text)

    def test_enhancement_does_not_claim_ai_super_resolution(self):
        self.assertIn("not AI super-resolution", self.python_text)
        self.assertIn("cannot recreate detail absent from a 360p source", self.python_text)



class DuplicateHeaderMigrationContractTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.apps_text = APPS_SCRIPT_SOURCE.read_text(encoding="utf-8")

    def test_duplicate_headers_are_preflighted_before_any_migration_write(self):
        block = self.apps_text[
            self.apps_text.index("function ensureFuroraHeaders_("):
            self.apps_text.index("\nfunction getFuroraHeaderMap_", self.apps_text.index("function ensureFuroraHeaders_("))
        ]
        self.assertIn("const duplicatePlans = [];", block)
        self.assertIn("duplicate header '", block)
        self.assertIn("কোনো ডেটা পরিবর্তন করা হয়নি", block)
        self.assertLess(block.index("const duplicatePlans = [];"), block.index("duplicatePlans.forEach(plan =>"))
        self.assertIn("SpreadsheetApp.CopyPasteType.PASTE_NORMAL", block)

    def test_identical_or_one_sided_duplicate_cells_are_merged_without_deleting_columns(self):
        block = self.apps_text[
            self.apps_text.index("function ensureFuroraHeaders_("):
            self.apps_text.index("\nfunction getFuroraHeaderMap_", self.apps_text.index("function ensureFuroraHeaders_("))
        ]
        self.assertIn("if (!targetHasContent)", block)
        self.assertIn("plan.duplicateCols.forEach(col =>", block)
        self.assertIn(".clearContent();", block)
        self.assertNotIn("deleteColumn(", block)
        self.assertNotIn("deleteColumns(", block)

    def test_duplicate_header_migration_keeps_leftmost_header_as_canonical(self):
        self.assertIn("const canonicalCol = columns[0];", self.apps_text)
        self.assertIn("const duplicateCols = columns.slice(1);", self.apps_text)


class FreshStartResetContractTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.apps_text = APPS_SCRIPT_SOURCE.read_text(encoding="utf-8")
        cls.make_text = PYTHON_SOURCE.read_text(encoding="utf-8")

    def test_reset_creates_full_backup_before_any_data_mutation(self):
        block = self.apps_text[
            self.apps_text.index("function resetFuroraOperationalData()"):
            self.apps_text.index("\nfunction ensureFuroraHeaders_", self.apps_text.index("function resetFuroraOperationalData()"))
        ]
        self.assertLess(block.index("makeCopy("), block.index("ensureFuroraOriginalitySheets_(ss, true)"))
        self.assertLess(block.index("makeCopy("), block.index(".clearContent()"))

    def test_reset_preserves_all_duplicate_detection_archives(self):
        block = self.apps_text[
            self.apps_text.index("function resetFuroraOperationalData()"):
            self.apps_text.index("\nfunction ensureFuroraHeaders_", self.apps_text.index("function resetFuroraOperationalData()"))
        ]
        self.assertIn("Furora_Story_History", block)
        self.assertIn("Furora_Visual_Fingerprints", block)
        self.assertIn("Telegram File Unique ID", block)
        self.assertIn("ensureFuroraOriginalitySheets_(ss, true)", block)
        self.assertNotIn("backfillFuroraStoryHistoryFromQueue_()", block)

    def test_reset_does_not_delete_credentials_or_automation_triggers(self):
        block = self.apps_text[
            self.apps_text.index("function resetFuroraOperationalData()"):
            self.apps_text.index("\nfunction ensureFuroraHeaders_", self.apps_text.index("function resetFuroraOperationalData()"))
        ]
        self.assertNotIn("deleteAllProperties", block)
        self.assertNotIn("deleteTrigger", block)
        self.assertNotIn("deleteTriggers", block)
        self.assertIn("Script Properties", block)
        self.assertIn("setupFuroraSheet()", block)

    def test_reset_keeps_only_unique_clip_file_ids_in_clip_queue(self):
        block = self.apps_text[
            self.apps_text.index("function resetFuroraOperationalData()"):
            self.apps_text.index("\nfunction ensureFuroraHeaders_", self.apps_text.index("function resetFuroraOperationalData()"))
        ]
        self.assertIn('clipMap["Telegram File Unique ID"]', block)
        self.assertIn("if (col !== uniqueCol)", block)
        self.assertIn("seenFileIds[value]", block)

    def test_visual_fingerprint_archive_is_not_cleared(self):
        block = self.apps_text[
            self.apps_text.index("function resetFuroraOperationalData()"):
            self.apps_text.index("\nfunction ensureFuroraHeaders_", self.apps_text.index("function resetFuroraOperationalData()"))
        ]
        self.assertNotIn('getSheetByName("Furora_Visual_Fingerprints").clear', block)
        self.assertIn("Furora_Visual_Fingerprints", block)


class ResetQueueBackfillOrderContractTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        self.apps_text = APPS_SCRIPT_SOURCE.read_text(encoding="utf-8")

    def test_reset_skips_queue_backfill_and_preserves_existing_story_history(self):
        reset = self.apps_text[
            self.apps_text.index("function resetFuroraOperationalData()"):
            self.apps_text.index("\nfunction ensureFuroraHeaders_", self.apps_text.index("function resetFuroraOperationalData()"))
        ]
        ensure = self.apps_text[
            self.apps_text.index("function ensureFuroraOriginalitySheets_("):
            self.apps_text.index("\nfunction backfillFuroraStoryHistoryFromQueue_", self.apps_text.index("function ensureFuroraOriginalitySheets_("))
        ]
        self.assertIn("ensureFuroraOriginalitySheets_(ss, true)", reset)
        self.assertNotIn("backfillFuroraStoryHistoryFromQueue_()", reset)
        self.assertIn("if (!skipQueueBackfill) backfillFuroraStoryHistoryFromQueue_();", ensure)

    def test_normal_setup_still_runs_queue_backfill_after_header_setup(self):
        setup = self.apps_text[
            self.apps_text.index("function setupFuroraSheet()"):
            self.apps_text.index("\nfunction ensureFuroraHeaders_", self.apps_text.index("function setupFuroraSheet()"))
        ]
        self.assertIn("ensureFuroraHeaders_(queueSheet, FURORA_HEADERS", setup)
        self.assertIn("ensureFuroraOriginalitySheets_(ss)", setup)
