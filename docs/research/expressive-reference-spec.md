# Referenz-Samples aus Eleven v4 — Auftrag an den Owner (Version 2, Pilot zuerst)

Stand 2026-11-24 (Session 24, nach deinen Hörurteilen zu `s24-laughter` und
`s24-capability-census`). Ersetzt die 94-Clip-Bestellung vom 2026-11-23
(Git-Historie). Clip-Liste zum Abhaken und als Manifest-Vorlage:
[`expressive-reference-pilot.csv`](expressive-reference-pilot.csv). Hintergrund:
`LEARNINGS.md` L-2026-11-33…38, Harvest `docs/harvest/2026-11-24-session-24.md`.

**Ziel:** nicht Eleven nachbauen, sondern unserem Hybrid Fähigkeiten zugänglich
machen, für die uns **positive Beispiele fehlen**. Budget: höchstens 8 Minuten
Audio geplant, davon jetzt **≈ 3,7 Minuten (Pilot, 32 Clips, 3 308 Zeichen inkl.
Tags)**; Stufe 2 (≤ 3,0 Minuten) wird erst nach der Auswertung des Piloten
freigegeben; mindestens 2 Minuten bleiben Reserve für Wiederholungen.

## Was sich gegenüber der ersten Bestellung geändert hat

| Alte Bestellung | Neuer Stand (gehört von dir, n = 1) | Konsequenz |
|---|---|---|
| Flüstern: 16 Clips + Wechsel | lokal erschlossen: Steering 4/4, VoiceDesign-Flüsterbeschreibung 2/2, Hybrid-Regie 2/2 der vorgefilterten Takes | nur noch 2 Clips als **Positivkontrolle** der Ingest-Strecke |
| Lachen: 16 Clips | Lachen am Satzanfang lokal reproduzierbar: Präfix 8/8, vorgefilterte „lachend"-Regie 4/4 | extern nur „lachend **sprechen**" (Lachen in den Wörtern), 6 Clips |
| Weinen: 16 Clips | fehlt auf beiden Engines: „klingt traurig, aber kein sobbing oder voice breaks" (4/4 Takes) | **Kern des Piloten: 18 der 32 Clips**, zwei Intensitäten, drei passende Texte |
| Schreien: 16 Clips + Leiter | funktioniert im Hybrid mit gespeicherten Stimmen (2/2: Ausdruck 5, Natürlichkeit 5) | **gestrichen** |
| Englisch-Transfer: 20 Clips | Richtungen haben beim Flüstern ohne Englisch-Daten auf fremde Stimmen übertragen | gestrichen |
| volles Raster 4 Texte × 5 Ausdrücke | ein gemeinsamer neutraler Satz dient allen Ausdrücken als Gegenstück | weniger Neutral-Clips |
| Schnupfen, Singen, Lallen: nicht enthalten | VoiceDesign: verstopfte Nase 1 von 2 „sehr gut", Singen „Singsang, aber da", Lallen nur angedeutet | je 1 **Sonde** in Stufe 2: Wie klingt das beim Referenzsystem? |
| Alter, Dialekt: nicht enthalten | v4 dokumentiert beides nicht als steuerbar | nur 1 Akzent-Sonde; sonst andere Datenquelle (siehe unten) |
| — | nonverbale Ereignisse lassen sich als Code-Präfix exakt vor jeden Satz setzen | **neu in Stufe 2: Ereignis-Bibliothek** (Schluchzen, Seufzen, Luftholen, Räuspern, Lachen weiblich) |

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
  Output abgeleitet".

## Einstellungen (für alle Clips gleich)

- Modell `eleven_v4`, **Stability 40**, Similarity Standard; „Enhance" **aus**
  (fügt eigene Tags ein). Wert bitte im Manifest notieren, falls du abweichst.
- **Zwei Bibliotheksstimmen**, die Deutsch natürlich sprechen und auf Tags
  reagieren: eine weibliche (`f1`), eine männliche (`m1`), durchgehend dieselben.
  Kein Klon unserer Stimmen im Piloten: Für Steering und Achsen zählt die
  **Differenz** expressiv − neutral derselben Stimme; beim Flüstern hat eine so
  gewonnene Richtung auf fremde Stimmen übertragen. Ein Klon einer neutral
  eingesprochenen Vorlage würde laut Doku gerade beim Weinen schwächer reagieren.
- Ein Clip pro Datei, WAV (sonst MP3 192 kbit/s; Format im Manifest notieren),
  mono, keine Musik/Effekte. Dateiname wie in der CSV.
- Ablage: `data/research/expressive-reference/batch-01/` (git-ignoriert) mit der
  ausgefüllten `manifest.csv` (Kopie der Pilot-CSV; Spalte `prompt` anpassen,
  wenn du den Prompt ändern musstest; Spalte `note` für Auffälligkeiten).

**Hörkontrolle vor dem Behalten** (das ist der eigentliche Wert der Daten):

| Ausdruck | Behalten, wenn … | Verwerfen, wenn … |
|---|---|---|
| `neutral` | sachlich, ohne Emotion | hörbar gefärbt |
| `cry` / `tearful` / `sob` | Stimme bricht, Schluchzen/Luftholen hörbar, **der Text wird trotzdem gesprochen** | nur traurig-leise (das können wir schon); oder Weinen als Geräusch *vor* dem Satz und danach normal |
| `laugh` | Lachen **in** den Wörtern (lachend gesprochen) | nur ein „haha" davor (das können wir schon) |
| `whisper` | stimmlos | leise gesprochen |

Wenn ein Ausdruck nach den zwei kostenlosen Neugenerierungen nicht gelingt:
Clip auslassen und in `note` „nicht erreichbar" eintragen. Das ist ein Ergebnis,
kein Fehler.

## Pilot (32 Clips, ≈ 3,7 min, 3 308 Zeichen inkl. Tags)

Texte:

| ID | Text | Rolle |
|---|---|---|
| S0 | Der Zug nach Hamburg fährt heute um sieben Uhr vierzig von Gleis drei ab. | inhaltlich neutral, **ein** neutrales Gegenstück für alle Ausdrücke (train) |
| S1 | Im Keller stehen noch zwölf Kisten, die bis Freitag nach oben getragen werden müssen. | inhaltlich neutral, **test** (nie zum Extrahieren) |
| KC1 | Ich kann einfach nicht mehr, es ist alles zu viel. Ich habe so lange gewartet. | passt zum Weinen (train) |
| KC2 | Es tut mir so leid, ich wollte das alles nicht. Bitte geh jetzt nicht weg. | passt zum Weinen (train) |
| KC3 | Sie haben gesagt, er kommt nicht mehr zurück. Ich verstehe das einfach nicht. | passt zum Weinen (train) |
| KL | Das glaubst du mir nie, was heute passiert ist, er ist einfach ins Wasser gefallen! | passt zum Lachen (train) |

Je Stimme 16 Clips:

| Text | Fassungen (`expression`) | Prompt-Präfix (englischer Tag + deutscher Text) |
|---|---|---|
| S0 | `neutral`, `cry`, `laugh`, `whisper` | — · `[crying, sobbing, voice breaking]` · `[laughing while speaking, can't stop laughing]` · `[whispers]` |
| S1 | `neutral`, `cry`, `laugh` | wie S0 |
| KC1 | `neutral`, `tearful`, `sob` | — · `[on the verge of tears, voice trembling]` · `[sobbing uncontrollably, gasping between words]` |
| KC2 | `neutral`, `sob` | — · `[sobbing uncontrollably, gasping between words]` |
| KC3 | `neutral`, `sob` | wie KC2 |
| KL | `neutral`, `laugh` | — · `[laughing while speaking, can't stop laughing]` |

Warum diese 32:

1. **Codec-Gate** (Minuten nach dem Ablegen): Encode → Decode jedes Clips mit dem
   Qwen-12-Hz-Codec. Kann der Codec Schluchzen nicht wiedergeben, hilft kein
   Talker-Verfahren — dann sparen wir Stufe 2 dafür.
2. **Positivkontrolle** (`whisper`, 2 Clips): Die aus Referenz-Audio gewonnene
   Flüster-Richtung muss sich wie unsere selbst gewonnene verhalten. Tut sie
   das, ist ein späteres Scheitern beim Weinen ein Befund über Weinen und nicht
   über die Strecke.
3. **Weinen**: 10 Trainingspaare (5 je Stimme) plus 2 Testpaare — beim Flüstern
   reichten 12 Paare für eine Richtung, die auf fremde Stimmen überträgt.
   `tearful` → `sob` prüft, ob das Gewicht der Richtung die Stufe abbildet.
4. **Lachend sprechen**: 4 Trainingspaare, 2 Testpaare — bewusst knapp; zeigt, ob
   sich „Lachen in den Wörtern" von „Lachen davor" trennen lässt.

## Stufe 2 (≤ 3,0 min, erst nach dem Piloten; Reihenfolge = Priorität)

| Block | Clips | ≈ min | Frage | Bedingung |
|---|---:|---:|---|---|
| B **Ereignis-Bibliothek** (je Stimme, kurz, ohne langen Satz dahinter): `[sobs]` · `[sighs deeply]` · `[gasps]` · `[clears throat]` · `[laughs]` · `[sniffs]`, jeweils gefolgt von „Also gut." | 12 | 0,6 | Lassen sich fremde nonverbale Ereignisse als Code-Präfix vor unsere Stimmen setzen (gleiches Geschlecht)? Lokal mit eigenem Lachen 8/8 | — |
| C Mehr Paare für den Ausdruck, der im Piloten trägt (3 weitere Texte × 2 Stimmen × [neutral + Ausdruck]) | 12 | 1,4 | Reicht mehr Material für zuverlässiges Steering bzw. einen kleinen Adapter? | Codec-Gate bestanden, Richtung zeigt Wirkung |
| D Sonden, je 1 Clip + das vorhandene S0-neutral, eine Stimme: `[sings softly, lullaby melody]` Schlaflied · `[heavy cold, completely blocked nose, sniffling]` · `[very old, frail, trembling voice]` · `[slurred, drunk, heavy tongue]` · `[strong Bavarian accent]` mit bairisch geschriebenem Satz | 5 | 0,7 | Wie klingt das beim Referenzsystem — lohnt eine eigene Charge? | — |
| E Wechsel im Satz: `Ich wollte dir nur kurz etwas sagen. [whispers] Aber bitte erzähl es niemandem weiter.` · `Und dann ist er einfach, [laughs] einfach ins Wasser gefallen.` (× 2 Stimmen) | 4 | 0,3 | Vorlage für zeitlich begrenztes Steering (Ein/Aus an einer Textstelle) | — |

## Was wir bewusst **nicht** bestellen

- Flüster- und Schrei-Raster, Englisch-Transfer, vollständige Raster (siehe oben).
- Alters- und Dialektserien: v4 dokumentiert weder Dialekte noch Alter als
  steuerbar; dafür sind echte Sprecheraufnahmen mit Alters- und Herkunftsangabe
  (z. B. Common Voice Deutsch, CC0) die passendere Quelle — eigene Entscheidung,
  siehe `HANDSOFF.md`.
- Speech-to-Speech (Voice Changer) als Weg, eine Performance auf unsere Stimmen
  zu legen: interessant, aber ein anderes Modell und eine andere Frage.

## manifest.csv

UTF-8, eine Zeile pro Clip; Vorlage mit allen 32 Zeilen: `expressive-reference-pilot.csv`.

```csv
file,voice,language,text,expression,intensity,pair_id,split,prompt,note
f1_S0_neutral.wav,f1,german,"Der Zug nach Hamburg …",neutral,0,S0,train,"Der Zug nach Hamburg …",
f1_S0_cry.wav,f1,german,"Der Zug nach Hamburg …",cry,3,S0,train,"[crying, sobbing, voice breaking] Der Zug nach Hamburg …",
```

- `text`: nur die gesprochenen Wörter. `prompt`: exakt die Eingabe inkl. Tags.
- Zeilen mit gleicher `voice` + `pair_id` bilden mit ihrer `neutral`-Zeile ein
  Paar; je Paar darf jeder `expression`-Wert nur einmal vorkommen.
- `split`: `test` nur für S1.

## Danach

```powershell
backend\venv-rocm714\Scripts\python.exe -m backend.benchmarks.expressive_probe ingest --folder data\research\expressive-reference\batch-01
backend\venv-rocm714\Scripts\python.exe -m backend.benchmarks.expressive_probe steer --expression whisper --source reference --plan window   # Positivkontrolle
backend\venv-rocm714\Scripts\python.exe -m backend.benchmarks.expressive_probe steer --expression sob --source reference --plan window
backend\venv-rocm714\Scripts\python.exe -m backend.benchmarks.expressive_probe evaluate
```

`ingest` schreibt zuerst den Codec-Bericht (`ingest-report.json`) und eine
Hörseite. Die Hybrid-Gewichte bleiben unverändert; es entstehen nur kleine
Zusatzdateien (Richtungen, Präfixe), registriert in
`docs/research/model-artifacts.json`.
