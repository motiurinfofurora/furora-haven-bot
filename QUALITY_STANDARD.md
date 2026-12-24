# Furora Haven Premium Shorts Quality Standard

Prioritize finished-video quality over generation volume. Automated checks cannot guarantee views or monetization eligibility.

## Runtime and story
- Target final runtime: 20–24 seconds, vertical 9:16. The renderer enforces this exact range and requires narration to finish by 21 seconds, preserving at least three seconds for a visual-only payoff.
- Narration must finish within 21 seconds, leaving at least three seconds for a visual-only payoff; do not shorten or cut off the locked narration during rendering.
- First encoded frame must show the main story animal already performing a clear, readable action; no black frame, fade-in, logo intro, or slow landscape opening. Select the opening shot from the verified hook beat and preserve its action from the beginning of the source segment.
- Story must have a visible hook, development, and payoff. Title, script, and visual keywords must describe the same episode.
- Never pad runtime with generic footage, unrelated scenery, or repeated clips.

## Visual relevance and continuity
- Use real footage of animal species explicitly named in the current episode.
- Each accepted clip must identify a story species in its stock-video tags; species-specific searches must match that species.
- Reject cartoon, animation, illustration, 3D/CGI, toy, plush, game, mascot, and other synthetic-looking footage. Reject underexposed silhouettes, tiny/obscured subjects, and clips where the animal's face, body, or action cannot be read clearly; apply only restrained exposure correction so bright footage is not washed out.
- Never rewrite one animal species into another. Never use generic fallbacks such as cute puppy, cute kitten, cute rabbit, or cute animal.
- Prefer at least six Gemini-verified live-action scenes, selecting up to eight when available. If live-action coverage is insufficient, use a separate image-motion fallback made only from distinct Wikimedia Commons CC0/Public Domain photographs. Each still image must pass a separate Gemini Vision review against the immutable story, show a clearly visible real animal, meet the minimum resolution gate, and match a named species and story beat. Convert each accepted photograph into its own 4.2-second vertical 9:16 camera-motion scene with restrained, text-free motion graphics; retain source page and license metadata. Image-motion scenes must be labelled as image-based scenes, never described or counted as live-action footage. Do not use illustrations, CGI, collages, watermarked images, repeated photographs, frozen frames, or generic slideshow padding. Every named species must have at least one verified scene. The final edit still requires six unique scenes and at least 20 seconds of usable timeline capacity; if those requirements cannot be met, stop and request a fresh visual/story retry rather than lowering quality.
- Search using the opening hook and later story beats, including the species named in each beat. Interleave search coverage across species so one animal does not consume the full search budget. After beat-led queries, include broader common-action stock searches (running, walking, playing, jumping, swimming, grooming, eating) for the exact named species; Gemini Vision must still verify every clip against a visible locked-story beat.
- Choose the strongest usable shots, then order the selected shots by the approved story-beat sequence. Do not mechanically alternate species or create an unrelated montage. Use each unique shot once; never loop clips to fill runtime.
- Use restrained short dissolves; avoid repetitive wipes and artificial zooms.
- Stream large source files to disk (not memory), with a hard 250 MB per-source safety ceiling. Probe duration, split long sources into up to three non-overlapping cuts, and crop each cut to 1080x1920 at 30 FPS. Files above the ceiling are skipped safely; never bypass visual review because a source is large. Preserve natural fur, eyes, and colors.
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

- Gemini Vision is required for both video and still-image visual review. The existing GitHub Actions secret `GEMINI_API_KEY` (or supported `GOOGLE_AI_API_KEY`) is reused; no new paid API or service is introduced. If the key is missing or Vision cannot review a candidate, that candidate is rejected and generation fails closed when six acceptable scenes cannot be assembled.
- For each candidate video, sample two frames and compare them with the immutable approved story. A correct species alone is NOT enough: the clip must visibly depict a specific action, interaction, or event explicitly described in the locked story. For each still image, separately assess whether the photograph genuinely illustrates a specific story beat, species, or setting; the review must not claim that a still image proves movement or cause-and-effect.
- The Vision response must explicitly return `story_match=true` and a non-negative story beat index, as well as a recognized species and visible action. Missing, malformed, ambiguous, or negative match results are rejected.
- Never rewrite or regenerate the story to fit available media. Never fill runtime with generic, unrelated, or merely same-species footage. If neither verified video nor six acceptable image-motion scenes can be found, hold the row for review instead of rendering a montage.
- Sort accepted clips by the story beat index returned by visual review. This improves narrative order but does not prove that the same individual animal appears in every shot or that a continuous physical action occurred.
- AI review is an assistive filter, not proof of exact character identity or causal continuity. Manually inspect the complete final edit before approval.

## Low-resolution source enhancement

- Source clips at or below 720 pixels on their longest side receive conservative FFmpeg denoising and mild sharpening before Lanczos scaling to the 1080x1920 edit canvas.
- Higher-resolution source clips skip the low-resolution restoration filters to avoid unnecessary smoothing or sharpening.
- This is conventional restoration and resampling, not AI super-resolution. Upscaling cannot recover real detail absent from a 360p source.
- Preserve natural animal appearance: reject visibly artificial edges, altered markings, ringing, halos, or temporal flicker during visual review.
- Final output remains 1080x1920 at 30 FPS; output dimensions must not be represented as proof of native 1080p source detail.


## Cinematic motion graphics
- Apply restrained shot-specific camera movement to live-action scenes, with a stronger but still natural opening-hook push-in.
- Add subtle moving light sweeps, thin corner brackets, and tiny edge particles as graphic accents. Keep all graphic elements away from the central animal/action area; no text, decorative frames over faces, fake animal motion, or logo during the story.
- Vary pan phase and sweep speed between shots. Use transitions sparingly and preserve the visible story action; graphics must never substitute for relevant footage.
- Keep image-motion scenes clearly identified as photo-based scenes. Their Ken Burns movement and subtle bokeh treatment must not imply that the photographed animal itself moved.


## Temporary draft-generation mode (December 2026)
- To restore output volume while footage discovery is improved, use five distinct verified scenes instead of six and a Gemini visual-match threshold of 65 instead of 75.
- The primary story species must still be independently verified. Secondary species are best-effort and are included whenever suitable footage is found.
- This mode does not permit unrelated footage, unreviewed assets, repeated/frozen frames, or fake animal motion. Content safety, story lock, originality, minimum runtime, audio/render validation, and human publishing approval remain mandatory.
- Reassess and remove this temporary mode after stable successful generations; do not treat draft mode as permanent quality policy.
