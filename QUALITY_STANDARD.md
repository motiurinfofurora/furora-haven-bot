# Furora Haven Premium Shorts Quality Standard

Prioritize finished-video quality over generation volume. Automated checks cannot guarantee views or monetization eligibility; they prevent known low-quality outputs from being treated as publish-ready.

## Story preflight
- Narration is not forced to fill the runtime: keep it concise (no fixed word-count target), then let visible character action, reactions, pauses, and optional timed dialogue carry the story. Final MP4 is 34–50 seconds.
- First sentence is a direct action, surprise, or compelling question, with no slow introduction.
- At least three story beats: hook, development, and satisfying payoff.
- Episode title and visual keywords must be specific.

## Visual quality
- Use real animal footage relevant to animals named in the episode.
- Never substitute generic placeholder graphics for missing footage.
- If fewer than four relevant clips are found, fail the row for review.
- Aim for up to 16 relevant animal clips to reduce visual repetition across the longer runtime.
- The generator automatically adds an optional Google Sheet column named `Character Dialogue` if missing. Add one short timed line per row using `MM:SS|speaker|dialogue` (example: `00:08|puppy|Wait for me!`). Maximum 6 lines; leave blank if not needed. This adds character voice acting, not lip-synced animal speech.
- Preserve vertical 9:16 output and keep story footage free of burned-in captions/UI overlays.
- Final rendered runtime must be 34–50 seconds; reject outputs outside this range.

## Audio and publishing
- Keep narration intelligible and music underneath the voice.
- Use original episode-specific instrumental music, selected from both the Content Mood value and story keywords, with a more audible mix and a payoff lift.
- Mix optional timed character dialogue separately from narration; character lines are synthetic voice acting and must not be presented as real animal speech.
- Narration duration and finished-video duration are independent: visual-only beats can complete the 34–50 second runtime.
- Preserve existing Google Sheets contracts, Telegram approval/FORCE actions, staggered publishing, and daily limits.
- Review every finished video before approval; passing code checks is not a platform monetization guarantee.


## Complete audio design (automatic)
- Every rendered Short includes an original, episode-specific instrumental bed. Normalize the music stem to a consistent background level before the final mix; it must be clearly audible under narration and become more present during visual-only beats without masking speech or animal sounds.
- Search automatically for up to two species-relevant animal vocalizations and, when the story contains a clear matching action, one relevant Foley effect (such as a splash, soft footsteps, wing flutter, or leaves rustling). Accept only CC0 or Public Domain recordings; retain a local source/license record. If no suitable recording is available or the service is temporarily unavailable, continue safely with music rather than inserting an unrelated sound or failing the video.
- Place natural animal sounds and action Foley sparingly at story beats. Never synthesize human words as animal speech, force a vocalization when it does not fit the scene, or repeatedly loop one sound.
- Preserve narration clarity, original music, optional character voice acting (clearly fictional), and animal vocalizations as separate mix stems. Apply final loudness/peak normalization and retain the existing audio-stream and level quality gates.
- Audio quality checks must confirm that the final mix is audible and does not clip. A passing technical check is not a substitute for listening to the finished video.
