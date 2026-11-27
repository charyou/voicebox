# ADR-0013: Word times by forced alignment, owned by the server, cached per take

- **Status:** accepted, 2026-11-27 (implemented · technically tested · measured on ROCm on 56 real takes · seen in
  one rendered video, not yet judged by the owner)

## Context

The words lit up in a Creator video ran visibly ahead of or behind the voice (owner, 2026-11-27). The cut knew only
when a passage starts and ends; inside a passage the video renderer shared time out by the energy of the audio and
the subtitles by characters. On 56 real takes (de, en) that estimate put a word across a clear pause in 71 of 74
pauses. Word times are wanted for more than video: subtitles, navigation in the audio, word-accurate cuts.

## Decision

1. **Forced alignment, not recognition.** The text of every take is known (what the engine was given), so the
   words are aligned, not recognised: Meta's MMS forced aligner as shipped by torchaudio (`MMS_FA`, multilingual,
   romanised characters, 20 ms frames). Whisper word timestamps were the zero-download alternative; they align the
   recogniser's words, not ours, and are known to be coarser.
2. **The server owns it** (`POST /align`, capability `word_alignment`): it loads a model, and model loading and
   inference belong to the server (ADR-0001). It runs inside the single inference slot on the GPU, so it never
   competes with a TTS render for the device or the CPU (the torch ROCm wheel's CPU path is unusable for it).
3. **The Creator owns the result per take** (`works/<w>/words/<take>.json`, keyed by the spoken text): a take is
   aligned once, when a mix is made (and, if missing, before a video or a subtitle export), and every later cut,
   export and video reuses it. `creator/words.py` moves the words onto a cut's timeline (take offset, the line's
   place, an interruption that cuts the line: words never heard are `cut`).
4. **Honesty.** A word the aligner is unsure of (low score) or that has swallowed speech not in the text (too long
   for its letters) is *estimated* between its sure neighbours and marked so; a word without letters ("3") is
   matched or estimated. Nothing estimated is presented as measured. Without an aligning server everything stays
   as before and the manifest says word times are absent.
5. **Consumers read words, not the aligner:** the video spec (`cues[].words`), SRT/VTT chunk starts, the manifest
   (`segments[].words`). A future word-level cut or audio navigation uses the same per-take cache.

## Consequences

- A first mix of a part costs one alignment per take (about 0.28 s per take on the RX 9070 XT once warm; the first
  call after a server start loads the model, measured 60 s with warm-up for 30 takes).
- About 1.2 GB of model in the torch cache and on the device while loaded (`alignment.unload()` frees it).
- Takes made by another engine or imported audio work the same way; only the text must be what was said.
- Open: a word said differently (a number read as words) is matched by spelling only; romanisation covers Latin
  scripts well, other scripts need uroman (not installed).
