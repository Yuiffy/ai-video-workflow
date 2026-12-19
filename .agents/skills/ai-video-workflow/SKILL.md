---
name: ai-video-workflow
description: Create narrated explainer videos or edit existing local recordings with the AI Video Workflow repository. Use for generated explainers, OBS recording trimming and joining, subtitles, and fast subtitle restyling with the user's danmaku-ts caption style.
---

# AI Video Workflow

## AI 漫剧与角色对白

For character-driven shorts and selective redubbing, follow [the approved Long Winter C workflow](../../../projects/sui-longwinter/README.md). Keep the picture locked, preserve performances that work, and time replacement lines against the original speech. Use a fresh output directory and keep references, takes and renders local.

## Choose the work path first

- **Existing OBS/local recordings:** follow [docs/recording-subtitles.md](../../../docs/recording-subtitles.md). Trim/join original media, reuse existing subtitles and edit timings, and apply the user's subtitle style. This path needs no generated footage, TTS, project.json, doctor or generation planning.
- **Only changing subtitle size/font/style:** use that document's restyle shortcut. Reuse reviewed SRT and existing render commands; do not transcribe or re-investigate the whole video. Generate two representative preview frames, inspect them, then render once without adding a user-confirmation checkpoint.
- **Upscaling low-resolution footage:** use [docs/video-enhancement.md](../../../docs/video-enhancement.md) and the optional `python -m src.video_enhance` command. Compare a short original/Lanczos/ULTRA sample first; add denoise/deblur only when texture survives review. Enhance individual SDR shots before joining and burning subtitles. Preserve frame rate/audio; treat frame generation and HDR as separate workflows.
- **New narrated/generated explainers:** use the workflow below.

## Narrated and generated explainers

Work from the repository root. Read README.md for commands and the selected
project.json for scene order, narration and local inputs. For history videos,
ground milestones in commits and the user's reference material; retain a source
map with the example rather than inventing dates from filenames.

Codex authors the script, prompts and HTML. Project JSON is the narration source
of truth; keep the readable script synchronized. Let each HTML scene explain one
idea with a diagram or concrete example. Generated footage can illustrate that
idea while the webpage owns precise text and relationships.

For explainer decks, follow `docs/visual-explainer-workflow.md`. Lock the
whole-film outline and factual source map first, then work on one slide at a
time. For each slide, provide only its local brief, adjacent-slide transitions,
style constraints and relevant source evidence to the AI; generate its motion,
render representative frames, review factual/visual alignment, and revise that
slide before proceeding. Do not ask one unconstrained prompt to write and animate
the entire deck. Integrate slides through shared design tokens and one coherent
narration timeline, then review pacing and continuity across the whole film.

Give each shot one meaningful primary action, then let the result settle and
remain readable. Use optional `Scene.motion_plan` for narration-bound frame
timing; follow the contract in `docs/visual-explainer-workflow.md` and implement
the actual semantic motion in the HTML deck. Changing narration requires a new
timing plan. Compare against the existing slide with the same audio and visuals;
inspect action, hold, end and burned-caption frames before claiming improvement.

## Produce and review

- Run `python -m src.cli doctor`, then `plan <project.json> --dry-run`.
- Within the user's existing generation authorization, use `jimeng` to submit
  new scenes. It resumes saved IDs. `poll` refreshes and downloads those IDs.
  Timeout or stale list_task state is not grounds for a paid resubmission.
  Recover uncertain submissions with `adopt --scene ID --submit-id ID`.
- For local MiniMax H3 via Tela, start `tools/start_minimax_h3.ps1`; use `video`, `poll`,
  `run` and `render` with `--video-provider minimax_h3`, or set the project's
  `video_provider` to `minimax_h3`. `minimax` is a local-only generation shortcut.
  Local jobs are separate from Dreamina jobs; keep the same provider when rendering.
  The default 5080 profile caps shots at 2 seconds (56 frames), 512×288, 8 steps.
  Use `image` for Tela stills when the user selects Tela. See `docs/tela.md` for
  keyframes, references, parameters and storage.
- Use `voice` for TTS → RVC. RVC is voice conversion, so do not describe it as
  an independent TTS model. A voice reference alone is not proof of output voice;
  use `already_target_voice` only for a confirmed input or chosen TTS voice.
- HTML decks expose `window.renderAt({slide,time,duration})` and `[data-slide]`.
  The renderer records explicit frames, preserving narration length.
- Use `render` for mixed footage/HTML or `record` for an HTML-only video.
  The final MP4, SRT and timeline are under the project's ignored outputs.
- Inspect representative frames from every chapter, first/last frames, subtitle
  boundaries and audio duration. ASR can catch missing words but cannot prove
  natural voice quality. Do not claim to have listened if only ASR was checked.

Source code is public; local models, credentials, character references and
generated media stay ignored. A video-generation request does not itself authorize
posting the result to an external video platform.
