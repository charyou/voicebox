"""Voicebox Studio Creator: works, interpretation, casting, production, retakes and exports.

Companion-owned (ADR-0009). The package never imports an engine; it reaches the Voicebox server only through its
HTTP contract and the Studio assistant only through ``llm.Assistant``. Module map:

* ``text``       verbatim text -> atoms (deterministic; the model never retypes the user's words)
* ``store``      works, parts, segments, takes, cuts as plain files under ``data/studio-creator``
* ``llm``        assistant providers (ChatGPT sign-in, API key) and tolerant JSON calls
* ``director``   prompts and validation: understand, direct, cast, write, revise
* ``voicebox``   the HTTP client for the Voicebox server
* ``screen``     take checks with reasons (words, defects, level, pace, speaker)
* ``mix``        montage: trim, level, gaps, limiter, cue sheet
* ``production`` background jobs: analyse, cast, render, retake, cut
* ``exports``    MP3 / WAV / manifest / subtitles / stems / video
* ``service``    the operations the companion routes (and agents) call
"""
