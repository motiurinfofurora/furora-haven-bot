# Furora Haven Premium Shorts Quality Standard

Prioritize finished-video quality over generation volume. Automated checks cannot guarantee views or monetization eligibility.

## Runtime and story
- Target final runtime: 20–24 seconds, vertical 9:16.
- Narration should be concise and normally no longer than 21 seconds, leaving a short visual payoff.
- First frame must show the main story animal already performing a clear action; no logo intro or slow landscape opening.
- Story must have a visible hook, development, and payoff. Title, script, and visual keywords must describe the same episode.
- Never pad runtime with generic footage, unrelated scenery, or repeated clips.

## Visual relevance and continuity
- Use real footage of animal species explicitly named in the current episode.
- Each accepted clip must identify a story species in its stock-video tags; species-specific searches must match that species.
- Reject cartoon, animation, illustration, 3D/CGI, toy, plush, game, mascot, and other synthetic-looking footage.
- Never rewrite one animal species into another. Never use generic fallbacks such as cute puppy, cute kitten, cute rabbit, or cute animal.
- Select a compact edit of 4–6 unique relevant clips for the normal 20–24 second target. For multi-species stories, require at least two verified clips per named species; if that coverage is unavailable, fail the row for review rather than inventing continuity.
- Search using the opening hook and later story beats, including the species named in each beat. Interleave search coverage across species so one animal does not consume the full search budget.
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

## Optional AI visual inspection
- When the GitHub Actions secret `GEMINI_API_KEY` is configured, sample two frames from each candidate clip and ask Gemini Vision to score visible species/action/story relevance.
- Rank stronger visual matches first and reject clips scored below the configured relevance threshold. The model must judge visible evidence only; it must not claim an unseen rescue, contact, or action.
- If the secret is not configured, the existing strict Pixabay species/tag gate continues unchanged. If the Vision API is temporarily unavailable for a candidate, log the failure and retain the existing species/tag-checked clip so an optional service outage does not break the established workflow.
- AI scores are an assistive filter, not proof of exact character identity or continuous action. Manually inspect the final edit before approval.
