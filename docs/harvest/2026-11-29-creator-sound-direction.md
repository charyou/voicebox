# Harvest 2026-11-29 — Creator sound direction: theses, what the real runs taught, what is open

Session 31. Decision: [ADR-0016](../adr/0016-creator-sound-direction.md). Reference: `tools/studio/CREATOR.md`
(section *Sound*). Numbers: L-2026-11-69. **Nothing here was listened to by the owner**; where a sentence says
"better" it means measured or read, never heard.

## 1. North-Star theses (what the slice bets on)

1. **The text already knows its sound.** Sound design is a reading, like direction: places, weather, the door
   somebody opens are in the words. So the director that reads the part for voices reads it for sound, an event
   must quote the words it comes from, and nothing is invented because a library has it.
2. **The question is not which sounds, but how much.** A slam poem and a river fairy tale differ less in their
   sounds than in how much sound they bear. So the plan has tiers and the product has one control — the amount —
   that turns the same plan up, down or off without the assistant, a search or a voice.
3. **Silence is planned, not left over.** A dry stretch is an item of the plan with a reason ("the first falling
   silent must not be filled"), shown to the author like a sound.
4. **A place is a character.** It has a name, a description and one recording, and it returns. Consistency over
   chapters is identity, not a matching rule: the same entry, hence the same file.
5. **Music, places, sounds and voices are one mix and one view.** The author thinks in scenes, not in layers: what
   is heard here, why, does it play now.
6. **A machine may choose a sound, but only an ear accepts it.** The check finds damaged files; the assistant
   reads titles. Every recording is one click from being heard alone, one click from its alternative, and the mix
   one click from the same mix without sound.
7. **Open first, generated when nothing exists.** A recorded door is a better door than a generated one and costs
   nothing; a sound no library holds is where a generator earns its call.

## 2. What the real runs taught (copies of three productions; originals only read)

| Observation | Where | What changed |
|---|---|---|
| The director is restrained by itself and argues well (dry opening "so the steps do not double the rhythm") | all three | nothing; the weak layers were after the plan |
| Places 31 dB under the voices: "subtle", the director's "quieter" and a cautious default stacked | Rotkäppchen, Castle Victoria | default −20 dB, steps of 4 dB, subtle −3 dB |
| A 10 s ringtone for "one short ring" played 8 s under three lines | Rotkäppchen | the director says how long an event is heard; a recording is played to a natural gap near that length |
| "ballroom room tone" reused a café room tone with soda machines | Castle Victoria | reuse only when the words that name the thing match; the rest goes to the assistant as candidates |
| One phrase without results left the entrance hall silent | Castle Victoria | the phrase is retried more plainly; the assistant proposes other words for an empty list |
| A recording with a warning was taken though nothing else was tried | Castle Victoria | a clean recording is preferred among up to three fetched |
| Every work got "subtle", the fairy tale too | all three | the stance is described by what a text is; the fairy tale went to atmospheric, the other two stayed |
| Steps and a page turn of muted passages would have played after the last line | Eine Stadt lang | a sound belongs to its passage; muted passages are not shown to the director |
| A dog lapping peaked at 0.70 against about 0.5 for the voices | Eine Stadt lang | an event's peaks are held near −8 dBFS at the default level |
| A note that asked for another character of the rivers got the same recordings back | Eine Stadt lang | a changed sound excludes its old recording and keeps it as an alternative |
| A second plan from scratch named the same places and kept their recordings | Rotkäppchen, Castle Victoria | nothing: this is the consistency the sound world is for |

## 3. Rejected, and why

See ADR-0016 (*Rejected*): a generative API as the first source, Freesound's own API, a local generative model,
procedural synthesis, one joint call for music and sound, a timeline or mixer UI, fetching every planned sound.
Two more that were built and removed during the slice: a fixed fallback of "first two words plus ambience" (it
found nothing for the entrance hall: the first words of "distant reception hall murmur" are the describing ones),
and reusing a library sound at 60 % of matching words (the café as a ballroom).

## 4. Open questions (ranked by what the owner's listening decides)

1. **Are the levels right?** Places sit 20–27 dB under the voices; nothing but an ear says whether that is "a room"
   or "nothing". The first three trials of `sound-direction` answer it.
2. **Is a recording chosen from its title good enough?** Unknown hit rate. If single recordings fail by ear, the
   next step is an audition before acceptance: fetch three, let the author (or a text-audio model, see 5.3) choose.
3. **Does "subtle" help a text that works without sound?** The trials on the slam poem and Castle Victoria ask
   exactly this; "the same" is an answer that keeps the default at voices only.
4. **MP3 previews:** audible under a voice? If yes: Freesound's API with the owner's key, same catalogue.

## 5. Opportunities

1. **Sound on a word.** Word times exist per take (ADR-0013): "Klick." could sit on the spoken word, a door on
   "creaked". The director already asked for it in the first run.
2. **Room on the voices.** A hall is not only a bed under dry voices; a short convolution or a send per ambience
   would put the voices into the place. Needs listening before anything else.
3. **A text-audio model as a second opinion** (CLAP-class, local): rank fetched candidates against the description
   before the assistant's choice is taken. Small, CPU-capable, and it is the first check that "hears".
4. **A generator as the second source** for what no library holds (a dragon, a spell): same two functions, a paid
   call the owner approves, the result stored in the same library with its licence.
5. **The library as a page:** every sound Studio holds, where it is used, licences and credits in one list
   (`GET /creator/sounds` exists).
6. **Sound for agents:** the routes are the surface today; three MCP tools (develop, set amount, compare) would
   cover the loop.

## How to maintain this document

Dated and immutable. Items graduate to `HANDSOFF.md`, ADRs or `LEARNINGS.md`; corrections go into a new harvest.
