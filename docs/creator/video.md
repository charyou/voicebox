# Creator video export — architecture, limits and where it can go

Status 2026-11-27. Measurements: `LEARNINGS.md` L-2026-11-62 (parallel workers), L-2026-11-64 (renderer research).
Word times: ADR-0013.

## What exists (implemented · tested · used by the owner)

```
cut (immutable)  ──►  video_spec(sheet, words)  ──►  Audiogram(audio, spec, format)  ──►  encode_* / mux  ──►  MP4
creator/exports.py     content: who speaks when,       look: one template ("light        generic: frames → H.264
                       what, mood, word times,         ring" stage, waveform for          segments, parallel
                       title, line on screen           narrators, captions, shelf)        workers, join, sound
```

| Layer | Where | How general it is |
|---|---|---|
| Content | `exports.video_spec` | A JSON cue sheet: title, subtitle, line, speakers (label, colour, style), cues (start, end, speaker, text, mood, event, measured `words`), counters. Mostly look-independent; one look decision leaks in: `video_spec` decides that narrators are drawn as `line` and characters as `orb`. |
| Look | `tools/studio/audiogram.py` `Audiogram` | One template. Layout per format is an `if` on the aspect ratio inside `__init__`; colours, fonts, ring shapes are module constants. `frame(t)` is a pure function of the time (noise seeded per frame). The ring's angle-only inputs (`_ring`) feed either a fused numba pass or the numpy reference (`_stage`). |
| Format | `FORMATS` | Three canvases (9:16, 16:9, 1:1), 30 fps fixed by the exporter. |
| Encoding | `encode_video`, `encode_parallel`, `mux` | Independent of the look: any object with `frames(a, b)` and a worker command can use it. libx264 medium CRF 19, AAC 192k, faststart, metadata. |
| Orchestration | `service.export_video`, Export tab | One video per (cut, format): file `<work>_<part>_<cut>_<format>.mp4`. Runs as a cancellable job; aligns words first. |

## Shorts (ADR-0019, 2026-12-02)

A short's video is the same template on the short's own cut. `video_spec` adds, when the cut has a `short` block:
`hook` (the headline, drawn above the stage; the stage moves down to make room: 9:16 `cy` 0.43, 1:1 `cy` 0.47 with a
smaller ring and no shelf, 16:9 in the caption column), `clips` (each clip's chapter label - shown as the subtitle
while the clip is heard, when the clips come from several places - and its speakers: the shelf shows only the clip's
speakers) and `end_card` (`{text, start}`: the stage dims, the work's title and the line come up for the last
seconds; a line equal to the title is not repeated). For every video, a title is shortened with an ellipsis where it
would reach the small print, and a shelf that fits neither one row nor two balanced rows fills up to three rows
instead of leaving the frame (one row and two balanced rows are drawn exactly as before). An 80-second short draws in
about a minute with the numba stage on the reference machine.

## Where a richer video product will hit limits

1. **Identity of a video.** Today a video is named by cut and format. Templates, clips, looks and variants need a
   *recipe* (template, format, time range, look, line, renderer) stored next to the file (`<file>.video.json`) and
   part of the name or a short hash; the Export tab then lists videos by recipe. Cheap to add when the second
   variant arrives; nothing today prevents it.
2. **Look vs content.** The narrator/character style choice belongs to the template, not to `video_spec`.
3. **Time ranges.** The renderer can already draw any stretch (`frame_range(start, end)`); exports always draw the
   whole cut. Shorts (ADR-0019) solved the product need differently: a short is a cut of its own, so its video is a
   whole cut again.
4. **Assets and looks.** Cover, background image, brand colours, fonts: a per-work *look* (like the video line:
   Studio default, work override) handed to the template as parameters. The background is already a precomputed
   layer, so an image background costs nothing per frame.
5. **2D compositing is the next bottleneck.** With a GPU stage the per-frame cost is PIL text, the waveform strip
   and buffer copies (about 16 ms of 19 ms per frame, L-2026-11-64). Captions change a few times per second: render
   each caption state once and composite it, or move text to the GPU (glyph atlas) when templates multiply.
6. **Preview.** `still(t)` exists; a GPU stage draws a frame in about 2 ms plus text, which makes an interactive
   preview (scrub a scene, change a look, see it immediately) realistic. A 10-second preview render is a clip.

## What is deliberately not built yet

No template framework, no registry, no recipe store: there is one template and one consumer. The seams that make
them cheap later exist: content as data, `frame(t)` pure, encoding separate, worker processes generic.

When the second template comes, the smallest sound step is: a `template` field in the recipe; templates as
classes with the `Audiogram` contract (`__init__(audio, spec, format, look)`, `frame(t)`, `frames(a, b)`,
`worker_spec()`); the worker CLI takes `--template`; `video_spec` stops choosing styles.

HTML-based composition (a browser renders each frame) is the most flexible way to build title cards and branded
layouts, but it is heavy to ship and (not measured here; a hypothesis) much slower per frame than a GPU stage; it
fits short title or end cards better than full-length audio-reactive productions.

## Renderer research (experimental, isolated; the product renderer is unchanged)

Measured on the owner's machine (Ryzen 7 5800X3D 8C/16T, RX 9070 XT, Windows 11), short format, one real cut
(3:16, `Eine Stadt lang` c025), full exports including encoding and sound. Prototypes: fused numba kernel, numba
with half-resolution glow, OpenGL fragment shader (moderngl) + PIL text, libx264 vs AMD AMF H.264.

| Renderer | Per frame (1 process) | Full export | Picture vs today |
|---|---|---|---|
| numpy, 8 processes (product until L-2026-11-65; now the fallback) | 109 ms | 197 s (1.00× real time) | — |
| fused numba, 8 processes (prototype; **in the product since L-2026-11-65: 68 s, 0.35×**) | 42 ms | 75 s (0.38×) | identical (max 1/255) |
| numba + half-resolution glow | 43 ms | not run | 61 dB; no gain |
| OpenGL shader, 1 process | 19 ms (stage 1.3 ms) | 133 s (0.68×) x264 · 124 s AMF | 51 dB, max 21/255 on 0.001 % of pixels |
| OpenGL shader, 4 processes | — | 66 s (0.33×) x264 · **53 s (0.27×) AMF** | as above |

Prototypes: `tools/studio/research/video_lab/`. Encoders at the same visual target: x264 40.8 dB, AMF 40.5 dB PSNR against lossless; AMF files 35 % smaller.

Concurrency with TTS on the same GPU (one observation each): TTS took 1.15-1.49 s per audio second alone, 1.64 during the shader render (1 process) and 2.92 during today's 8-process CPU render; the shader render was not slowed and its file was byte-identical (L-2026-11-64).

## Recommendation

1. **Done (L-2026-11-65):** the fused numba stage as the optimized path with numpy as fallback; 8 worker
   processes, 2 while the Creator renders voices (TTS +17 % instead of +48 %).
2. **Next, if videos become a product line:** a GPU stage (OpenGL via moderngl, or wgpu) in *one* process with
   cached caption layers and the AMF encoder: about the speed of 8 CPU workers while leaving the CPU almost idle,
   and the base for interactive previews and richer effects. Needs: a GL dependency in the Studio environment,
   a CPU fallback (numba/numpy), and the concurrency evidence below on more than one run.
3. **Not worth it:** half-resolution glow on the CPU (no gain after fusion), Rust/C++ for the stage (numba already
   reaches the memory-bound regime; the next 10× is the GPU, not native CPU code).
