# Referenz-Samples aus Eleven v4 — Auftrag an den Owner (Version 3, kleiner Pilot)

Stand 2026-11-24, Nachmittag (Session 24, nach deinen Hörurteilen zu
`s24-age-dial` und `s24b-own-laugh-and-sob`). Ersetzt Version 2 vom selben
Vormittag (32 Clips, Weinen als Kern) und die 94-Clip-Bestellung vom 2026-11-23
(beide in der Git-Historie). Clip-Liste zum Abhaken und als Manifest-Vorlage:
[`expressive-reference-pilot.csv`](expressive-reference-pilot.csv). Hintergrund:
`LEARNINGS.md` L-2026-11-33…42, Harvest `docs/harvest/2026-11-24-session-24.md`.

**Ziel:** nicht Eleven nachbauen, sondern unserem Hybrid Fähigkeiten zugänglich
machen, für die uns **positive Beispiele fehlen**. Budget: höchstens 8 Minuten
Audio geplant, davon jetzt **≈ 1,8 Minuten (Pilot, 16 Clips, 1 666 Zeichen inkl.
Tags)**. Alles Weitere (höchstens 4 Minuten) wird erst nach der Auswertung
freigegeben; mindestens 2 Minuten bleiben Reserve für Wiederholungen.

## Was sich geändert hat — und warum der Pilot kleiner wurde

| Thema | Stand (gehört von dir, n = 1) | Konsequenz für die Bestellung |
|---|---|---|
| **Weinen** | lokal erreicht: Schluchz-Präfix + traurige Regie, Ausdruck 5 und Natürlichkeit 5 bei allen vier Stimmen („extrem überzeugend") — bisher ein Text, ein Seed | **16 Wein-Clips gestrichen.** Es bleibt 1 Clip je Stimme als **Hörvergleich** (wie weint das Referenzsystem?), nicht zum Extrahieren. Fällt der Robustheitstest `s24c-crying-robust` negativ aus, kommen die Wein-Paare aus Version 2 zurück (Block W) |
| Lachen am Satzanfang | lokal erreicht: Präfix aus der eigenen Stimme 4/4, Person bleibt (Identität 5/5/4/5) | nicht bestellen |
| **Lachend sprechen** (Lachen in den Wörtern) | kein lokales Beispiel | **Kern des Piloten: 6 Clips** + 6 neutrale Gegenstücke |
| Flüstern | lokal erschlossen (Steering 4/4, VoiceDesign-Beschreibung 2/2) | 2 Clips als **Positivkontrolle** der Ingest-Strecke |
| Schreien | funktioniert im Hybrid (2/2) | gestrichen |
| Alter | „sehr alt" lokal erreicht (Vektor + Regie 4/4); Altersstufen in Jahren aus echten Sprechern gemessen, ungehört | nicht bestellen |
| Dialekt | v4 dokumentiert keine deutschen Dialekte; lokal: Akzent steckt in der Aussprache, nicht im Sprechervektor; Klone echter Dialektsprecher warten auf dein Urteil (`s24c-accent-clones`) | 1 Sonde in Stufe 2, sonst echte Sprecher |
| Schnupfen, Singen, Lallen | VoiceDesign: verstopfte Nase 1 von 2 „sehr gut", Singsang „da", Lallen angedeutet | je 1 Sonde in Stufe 2 |
| Nonverbale Ereignisse | als Code-Präfix exakt vor jeden Satz setzbar; fremdes Geschlecht passt nicht | Stufe 2: Ereignis-Bibliothek (Seufzen, Luftholen, Räuspern, Schniefen), je Stimme |

## Geprüfte Fakten zu Eleven v4 (offizielle Seiten, gelesen 2026-11-24)

- Modell-ID `eleven_v4` (nicht `eleven_v4_turbo`); Deutsch wird unterstützt.
  Deutsche **Dialekte sind nicht dokumentiert**; `[strong X accent]` gilt als
  experimentell und stimmabhängig.
- **Audio-Tags sind frei formulierbar** und kombinierbar (`[frustrated sigh]`,
  `[Low, steady voice, restrained urgency]`), auch mitten im Satz. Alle
  dokumentierten Beispiele sind englisch; zu Tags in deutschem Text gibt es
  keine Aussage → **Tags englisch, Text deutsch**. Dokumentiert sind u. a.
  `[laughs]`, `[starts laughing]`, `[laughs harder]`, `[whispers]`, `[sighs]`,
  `[crying]`, `[shouts]`, `[sings]`; `[sobs]` und `[gasps]` stehen in keiner
  Liste (als freie Beschreibung trotzdem zulässig).
- **Tags kosten Zeichen**: SSML und Audio-Tags zählen zur Zeichenzahl, ebenso
  Leerzeichen und Satzzeichen. Faustregel der Preistabelle: 1 000 Zeichen ≈ 1
  Minute. In der Weboberfläche sind **zwei Neugenerierungen kostenlos**, solange
  Prompt, Stimme und Modell unverändert bleiben — die zuerst ausschöpfen.
- Regler in v4: Stability und Similarity (Style/Speed entfallen, SSML und
  `<break>` werden nicht unterstützt). Niedrigere Stability = größere
  emotionale Bandbreite, sehr niedrig wird unberechenbar; empfohlener Start ≈ 50.
  `seed` ist „best effort", keine Determinismus-Garantie.
- Stimmen: v4 ist für Bibliotheks- und Professional-Clone-Stimmen empfohlen;
  Instant Clones sind genauer als in v3, geben aber **Sprechweise und Mängel der
  Vorlage** wieder, und Ausdrücke, die in der Vorlage fehlen, „may not be
  optimal". Voice-Design-Stimmen gelten als weniger performativ.
- Ausgabe: PCM/WAV bis 48 kHz (44,1 kHz ab Pro), sonst MP3 bis 192 kbit/s.
- Voice Changer (Speech-to-Speech) überträgt Flüstern, Lachen und Weinen einer
  Aufnahme auf eine andere Stimme, aber nur mit `eleven_multilingual_sts_v2`,
  nicht mit v4.
- **Nutzungsbedingungen:** Die öffentliche Prohibited Use Policy (Abschnitt 12,
  Stand 2026-10-09) untersagt, Output zum Trainieren oder Verbessern von
  KI-Modellen zu verwenden, sofern die geltenden Vertragsbedingungen es nicht
  erlauben. Deine ausdrückliche Freigabe muss also genau das abdecken; bitte
  lege den Nachweis zur Charge (`batch-01/CLEARANCE.txt`, ein Satz mit Datum und
  Quelle genügt). Steering-Richtungen, Achsen und Präfixe sind ebenfalls „aus
  Output abgeleitet". Der Wein-Clip dieser Version dient nur dem Hörvergleich.

## Einstellungen (für alle Clips gleich)

- Modell `eleven_v4`, **Stability 40**, Similarity Standard; „Enhance" **aus**
  (fügt eigene Tags ein). Wert bitte im Manifest notieren, falls du abweichst.
- **Zwei Bibliotheksstimmen**, die Deutsch natürlich sprechen und auf Tags
  reagieren: eine weibliche (`f1`), eine männliche (`m1`), durchgehend dieselben.
  Kein Klon unserer Stimmen: Für Steering zählt die **Differenz** expressiv −
  neutral derselben Stimme.
- Ein Clip pro Datei, WAV (sonst MP3 192 kbit/s; Format im Manifest notieren),
  mono, keine Musik/Effekte. Dateiname wie in der CSV.
- Ablage: `data/research/expressive-reference/batch-01/` (git-ignoriert) mit der
  ausgefüllten `manifest.csv` (Kopie der Pilot-CSV; Spalte `prompt` anpassen,
  wenn du den Prompt ändern musstest; Spalte `note` für Auffälligkeiten).

**Hörkontrolle vor dem Behalten:**

| Ausdruck | Behalten, wenn … | Verwerfen, wenn … |
|---|---|---|
| `neutral` | sachlich, ohne Emotion | hörbar gefärbt |
| `laugh` | Lachen **in** den Wörtern (lachend gesprochen), Text vollständig | nur ein „haha" davor und danach normal (das können wir schon) |
| `whisper` | stimmlos | leise gesprochen |
| `sob` | Stimme bricht, Schluchzen hörbar, der Text wird gesprochen | nur traurig-leise |

Wenn ein Ausdruck nach den zwei kostenlosen Neugenerierungen nicht gelingt:
Clip auslassen und in `note` „nicht erreichbar" eintragen. Das ist ein Ergebnis,
kein Fehler.

## Pilot (16 Clips, ≈ 1,8 min, 1 666 Zeichen inkl. Tags)

| ID | Text | Rolle |
|---|---|---|
| S0 | Der Zug nach Hamburg fährt heute um sieben Uhr vierzig von Gleis drei ab. | inhaltlich neutral (train) |
| S1 | Im Keller stehen noch zwölf Kisten, die bis Freitag nach oben getragen werden müssen. | inhaltlich neutral, **test** (nie zum Extrahieren) |
| KL | Das glaubst du mir nie, was heute passiert ist, er ist einfach ins Wasser gefallen! | passt zum Lachen (train) |
| KC1 | Ich kann einfach nicht mehr, es ist alles zu viel. Ich habe so lange gewartet. | Hörvergleich Weinen |

Je Stimme 8 Clips:

| Text | Fassungen (`expression`) | Prompt-Präfix (englischer Tag + deutscher Text) |
|---|---|---|
| S0 | `neutral`, `laugh`, `whisper` | — · `[laughing while speaking, can't stop laughing]` · `[whispers]` |
| S1 | `neutral`, `laugh` | wie S0 |
| KL | `neutral`, `laugh` | wie S0 |
| KC1 | `sob` | `[sobbing uncontrollably, gasping between words]` |

Warum diese 16:

1. **Codec-Gate** (Minuten nach dem Ablegen): Encode → Decode jedes Clips mit dem
   Qwen-12-Hz-Codec.
2. **Positivkontrolle** (`whisper`, 2 Clips): Die aus Referenz-Audio gewonnene
   Flüster-Richtung muss sich wie unsere selbst gewonnene verhalten. Tut sie
   das, ist ein späteres Scheitern beim Lachen ein Befund über Lachen und nicht
   über die Strecke.
3. **Lachend sprechen**: 4 Trainingspaare, 2 Testpaare — zeigt, ob sich „Lachen
   in den Wörtern" als Richtung gewinnen lässt. Aus zwei unpassenden Beispielen
   ging das lokal nicht (L-2026-11-35); beim Flüstern reichten 12 Paare.
4. **Hörvergleich Weinen** (2 Clips): dieselbe Zeile wie unser lokaler Test —
   damit hörst du direkt, wo unser Weinen gegenüber dem Referenzsystem steht.

## Stufe 2 (≤ 4,0 min, erst nach dem Piloten; Reihenfolge = Priorität)

| Block | Clips | ≈ min | Frage | Bedingung |
|---|---:|---:|---|---|
| L Mehr „lachend sprechen" (3 weitere Texte × 2 Stimmen × [neutral + laugh]) | 12 | 1,4 | Reicht mehr Material für zuverlässiges Steering bzw. einen kleinen Adapter? | Codec-Gate bestanden, Richtung zeigt im Piloten Wirkung |
| B **Ereignis-Bibliothek** (je Stimme, kurz): `[sighs deeply]` · `[gasps]` · `[clears throat]` · `[sniffs]`, jeweils gefolgt von „Also gut." | 8 | 0,4 | Lassen sich fremde nonverbale Ereignisse als Code-Präfix vor unsere Stimmen setzen (gleiches Geschlecht)? Eigene Lacher und das Schluchzen funktionieren | — |
| E Wechsel im Satz: `Und dann ist er einfach, [laughs] einfach ins Wasser gefallen.` · `Ich wollte dir nur kurz etwas sagen. [whispers] Aber bitte erzähl es niemandem weiter.` (× 2 Stimmen) | 4 | 0,3 | Vorlage für Ereignisse mitten im Satz (H50) | — |
| D Sonden, je 1 Clip, eine Stimme: `[sings softly, lullaby melody]` Schlaflied · `[heavy cold, completely blocked nose, sniffling]` · `[slurred, drunk, heavy tongue]` · `[strong Bavarian accent]` mit bairisch geschriebenem Satz | 4 | 0,6 | Wie klingt das beim Referenzsystem — lohnt eine eigene Charge? | — |
| W **Weinen** (die 16 Clips aus Version 2: S0/S1 `cry`, KC1–KC3 `neutral`/`tearful`/`sob`) | 16 | 1,9 | Richtung „weinend" aus Referenzen | **nur wenn `s24c-crying-robust` negativ ausfällt** |

## Was wir bewusst **nicht** bestellen

- Wein-, Flüster- und Schrei-Raster, Lachen am Satzanfang, Englisch-Transfer.
- Alters- und Dialektserien: Dafür sind echte Sprecher mit Alters- und
  Herkunftsangabe die passendere Quelle (Common Voice Deutsch, lokal ausgewertet:
  L-2026-11-41/42).
- Speech-to-Speech (Voice Changer): ein anderes Modell und eine andere Frage.

## manifest.csv

UTF-8, eine Zeile pro Clip; Vorlage mit allen 16 Zeilen: `expressive-reference-pilot.csv`.

```csv
file,voice,language,text,expression,intensity,pair_id,split,prompt,note
f1_S0_neutral.wav,f1,german,"Der Zug nach Hamburg …",neutral,0,S0,train,"Der Zug nach Hamburg …",
f1_S0_laugh.wav,f1,german,"Der Zug nach Hamburg …",laugh,3,S0,train,"[laughing while speaking, can't stop laughing] Der Zug nach Hamburg …",
```

- `text`: nur die gesprochenen Wörter. `prompt`: exakt die Eingabe inkl. Tags.
- Zeilen mit gleicher `voice` + `pair_id` bilden mit ihrer `neutral`-Zeile ein
  Paar; je Paar darf jeder `expression`-Wert nur einmal vorkommen.
- `split`: `test` nur für S1; `benchmark` = nur zum Anhören (KC1).

## Danach

```powershell
backend\venv-rocm714\Scripts\python.exe -m backend.benchmarks.expressive_probe ingest --folder data\research\expressive-reference\batch-01
backend\venv-rocm714\Scripts\python.exe -m backend.benchmarks.expressive_probe steer --expression whisper --source reference --plan window   # Positivkontrolle
backend\venv-rocm714\Scripts\python.exe -m backend.benchmarks.expressive_probe steer --expression laugh --source reference --plan window
backend\venv-rocm714\Scripts\python.exe -m backend.benchmarks.expressive_probe evaluate
```

`ingest` schreibt zuerst den Codec-Bericht (`ingest-report.json`) und eine
Hörseite. Die Hybrid-Gewichte bleiben unverändert; es entstehen nur kleine
Zusatzdateien (Richtungen, Präfixe), registriert in
`docs/research/model-artifacts.json`.
