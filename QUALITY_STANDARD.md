# Furora Haven Premium Shorts Quality Standard

Prioritize finished-video quality over generation volume. Automated checks cannot guarantee views or monetization eligibility.

## Runtime and story
- Target final runtime: 20–24 seconds, vertical 9:16. The renderer enforces this exact range and requires narration to finish by 21 seconds, preserving at least three seconds for a visual-only payoff.
- Narration must finish within 21 seconds, leaving at least three seconds for a visual-only payoff; do not shorten or cut off the locked narration during rendering.
- First frame must show the main story animal already performing a clear action; no logo intro or slow landscape opening.
- Story must have a visible hook, development, and payoff. Title, script, and visual keywords must describe the same episode.
- Never pad runtime with generic footage, unrelated scenery, or repeated clips.

## Visual relevance and continuity
- Use real footage of animal species explicitly named in the current episode.
- Each accepted clip must identify a story species in its stock-video tags; species-specific searches must match that species.
- Reject cartoon, animation, illustration, 3D/CGI, toy, plush, game, mascot, and other synthetic-looking footage.
- Never rewrite one animal species into another. Never use generic fallbacks such as cute puppy, cute kitten, cute rabbit, or cute animal.
- Select a compact edit of 6–10 unique relevant clips for the normal 20–24 second target. For single-species stories, require at least six verified clips; for multi-species stories, require at least three verified clips per named species; if that coverage is unavailable, fail the row for review rather than inventing continuity.
- Search using the opening hook and later story beats, including the species named in each beat. Interleave search coverage across species so one animal does not consume the full search budget. After beat-led queries, include broader common-action stock searches (running, walking, playing, jumping, swimming, grooming, eating) for the exact named species; Gemini Vision must still verify every clip against a visible locked-story beat.
- Choose the strongest usable shots, then order the selected shots by the approved story-beat sequence. Do not mechanically alternate species or create an unrelated montage. Use each unique shot once; never loop clips to fill runtime.
- Use restrained short dissolves; avoid repetitive wipes and artificial zooms.
- Normalize shots to 1080x1920, square pixels, 30 FPS, and compatible pixel format. Preserve natural fur, eyes, and colors.
- Thumbnail must use a frame from the first relevant shot. Avoid misleading claims or clutter.
- Logo may appear only briefly over the final moving story shot; it must not cover the animal or replace the payoff.
- Manually review every rendered video. Stock tags cannot prove that action and character relationships match the story.

## Audio
- Use clear natural American English narration above the music.
- Use original episode-specific instrumental music, mixed below narration and gently lifted during visual-only payoff.
- Use animal vocalizations and Foley only when supported by the actual species/action. Accept CC0 or Public Domain recordings and retain source/license records.
- Never insert unrelated animal sounds or fake animal dialogue. Optional character voice acting must be clearly fictional.
- Check for clipping, distortion, missing audio, and speech/music balance. A technical loudness pass is not a substitute for listening.

## Publishing and approval
- Preserve Google Sheets queue contracts, Telegram approval/FORCE actions, cooldowns, and daily limits.
- Generated files must pass technical and visual relevance gates before release upload and Telegram approval.
- Do not auto-publish merely because rendering succeeded. Passing code checks is not a guarantee of views or monetization.

## Mandatory AI visual inspection and story lock
- Pixabay discovery must translate each locked beat into short species/action queries and prioritize explicitly named multi-animal pairs before broad per-species fallback searches. This improves candidate relevance without rewriting the story or weakening Gemini visual verification. The phrase builder also carries simple plural references (for example, “they”) forward from the immediately preceding animal beat.

- Gemini Vision is required by the current video-generation code. The GitHub Actions secret `GEMINI_API_KEY` (or supported `GOOGLE_AI_API_KEY`) must be configured; if it is missing or the Vision service cannot review a candidate, that candidate is rejected and generation fails closed when sufficient verified footage is unavailable.
- Sample two frames from each candidate clip and compare them with the immutable approved story. A correct species alone is NOT enough: the clip must visibly depict a specific action, interaction, or event explicitly described in the locked story.
- The Vision response must explicitly return `story_match=true` and a non-negative story beat index, as well as a recognized species and visible action. Missing, malformed, ambiguous, or negative match results are rejected.
- Never rewrite or regenerate the story to fit available stock footage. Never fill runtime with generic, unrelated, or merely same-species footage. If suitable clips cannot be found, hold the row for review instead of rendering a montage.
- Sort accepted clips by the story beat index returned by visual review. This improves narrative order but does not prove that the same individual animal appears in every shot or that a continuous physical action occurred.
- AI review is an assistive filter, not proof of exact character identity or causal continuity. Manually inspect the complete final edit before approval.
