# Referenz-Samples aus Eleven v4 — Stand der Anforderungen (Version 4: derzeit nichts zu generieren)

Stand 2026-11-24, Abend (Session 24, nach deinen Hörurteilen zu den drei
`s24c`-Experimenten). Ersetzt Version 3 vom Nachmittag (16 Clips), Version 2
(32 Clips) und die 94-Clip-Bestellung vom 2026-11-23 (alle in der Git-Historie).
Hintergrund: `LEARNINGS.md` L-2026-11-33…44, Harvest
`docs/harvest/2026-11-24-session-24.md` (Abschnitt 8).

**Kurz:** Wir müssen im Moment **nichts extern generieren**. Vom Budget (bis zu
8 Minuten geplant, 10 mit Wiederholungen) ist nichts verbraucht. Es bleibt ein
einziger bedingter Block von 14 Clips (≈ 1,5 Minuten, 1 414 Zeichen inkl. Tags),
der nur dann sinnvoll ist, wenn dir die lokal eingesetzten Lacher mitten im Satz
(`s24d-events-and-accent`) nicht als „lachend sprechen" genügen.

## Prüfung jeder früheren Anforderung

| Anforderung | Lokaler Stand | Urteil |
|---|---|---|
| **Weinen** (zuletzt noch 2 Vergleichs-Clips) | von dir gehört: 4 Stimmen, 4 Texte, 3 Seeds, 12 von 12 überzeugend („unbedingt ausbauen"); der Stimmwechsel bei Emma ist messbar behoben (zwei Codebücher), dein Urteil dazu steht aus | **entfällt** — auch der Hörvergleich; ein Referenz-Weinen würde keine Entscheidung mehr ändern |
| Lachen am Satzanfang | eigener Lach-Präfix je Stimme 4/4, Person bleibt | entfällt |
| **Lachend sprechen** (Lachen in den Wörtern) | neu: Lachen lässt sich an einer Pause mitten im Satz einsetzen (Text vollständig in 14 von 16 Takes, Lach-Score im Fenster 8 von 8 erhöht) — ungehört | **bedingt**: nur wenn dir das in `s24d` nicht genügt |
| Flüstern | lokal erschlossen | entfällt; 2 Clips Positivkontrolle nur zusammen mit dem bedingten Block |
| Schreien | funktioniert im Hybrid | entfällt |
| Ereignis-Bibliothek (Seufzen, Luftholen, Räuspern, Schniefen) | Ereignisse aus beliebigen Spendern lassen sich mit zwei Codebüchern auf jede Stimme setzen (gemessen); Spender können eigene Takes sein | entfällt vorerst |
| Wechsel mitten im Satz | lokal umgesetzt (siehe oben) | entfällt |
| Alter | „älter" und „sehr alt" lokal; feinere Stufen sind für dein Ohr nicht mehr unterscheidbar — ein Referenzsystem würde daran nichts ändern | entfällt |
| Dialekt | v4 dokumentiert keine deutschen Dialekte; lokal tragen Klone echter Dialektsprecher den Akzent (Tendenz) | entfällt |
| Sonden Singen, Schnupfen, Lallen | VoiceDesign: verstopfte Nase 1 von 2 „sehr gut", Singsang „da", Lallen angedeutet | **optional**, je 1 Clip, reine Neugier — keine Entscheidung hängt daran |

## Bedingter Block L — „lachend sprechen" (14 Clips, ≈ 1,5 min, 1 414 Zeichen inkl. Tags)

Nur generieren, wenn die eingesetzten Lacher aus `s24d` nicht reichen. Liste zum
Abhaken und als Manifest-Vorlage: [`expressive-reference-pilot.csv`](expressive-reference-pilot.csv).

| ID | Text | Rolle |
|---|---|---|
| S0 | Der Zug nach Hamburg fährt heute um sieben Uhr vierzig von Gleis drei ab. | inhaltlich neutral (train) |
| S1 | Im Keller stehen noch zwölf Kisten, die bis Freitag nach oben getragen werden müssen. | inhaltlich neutral, **test** (nie zum Extrahieren) |
| KL | Das glaubst du mir nie, was heute passiert ist, er ist einfach ins Wasser gefallen! | passt zum Lachen (train) |

Je Stimme 7 Clips:

| Text | Fassungen (`expression`) | Prompt-Präfix (englischer Tag + deutscher Text) |
|---|---|---|
| S0 | `neutral`, `laugh`, `whisper` | — · `[laughing while speaking, can't stop laughing]` · `[whispers]` |
| S1 | `neutral`, `laugh` | wie S0 |
| KL | `neutral`, `laugh` | wie S0 |

Zweck: 4 Trainings- und 2 Testpaare für eine Richtung „Lachen in den Wörtern";
die zwei Flüster-Clips sind die Positivkontrolle der Ingest-Strecke (verhält
sich die aus Referenzen gewonnene Flüster-Richtung wie unsere eigene?). Aus zwei
unpassenden Beispielen ging eine Lach-Richtung lokal nicht (L-2026-11-35); beim
Flüstern reichten 12 Paare. Erster Schritt nach dem Ablegen ist das Codec-Gate
(Encode → Decode mit dem Qwen-12-Hz-Codec).

Falls der Block trägt, wären weitere Paare (3 Texte × 2 Stimmen × [neutral +
laugh], ≈ 1,4 min) der nächste Schritt — ebenfalls erst nach Auswertung.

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

## Einstellungen (falls der bedingte Block generiert wird)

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

Wenn ein Ausdruck nach den zwei kostenlosen Neugenerierungen nicht gelingt:
Clip auslassen und in `note` „nicht erreichbar" eintragen. Das ist ein Ergebnis,
kein Fehler.

## Was wir bewusst **nicht** bestellen

- Weinen (auch als Vergleich), Flüster- und Schrei-Raster, Lachen am Satzanfang,
  Ereignis-Bibliothek, Englisch-Transfer.
- Alters- und Dialektserien: echte Sprecher mit Alters- und Herkunftsangabe sind
  die passendere Quelle (Common Voice Deutsch, lokal ausgewertet: L-2026-11-41…43),
  und die verbleibenden Unterschiede liegen an der Grenze dessen, was sich per
  Ohr noch prüfen lässt.
- Speech-to-Speech (Voice Changer): ein anderes Modell und eine andere Frage.

## manifest.csv

UTF-8, eine Zeile pro Clip; Vorlage mit allen 14 Zeilen: `expressive-reference-pilot.csv`.

```csv
file,voice,language,text,expression,intensity,pair_id,split,prompt,note
f1_S0_neutral.wav,f1,german,"Der Zug nach Hamburg …",neutral,0,S0,train,"Der Zug nach Hamburg …",
f1_S0_laugh.wav,f1,german,"Der Zug nach Hamburg …",laugh,3,S0,train,"[laughing while speaking, can't stop laughing] Der Zug nach Hamburg …",
```

- `text`: nur die gesprochenen Wörter. `prompt`: exakt die Eingabe inkl. Tags.
- Zeilen mit gleicher `voice` + `pair_id` bilden mit ihrer `neutral`-Zeile ein
  Paar; je Paar darf jeder `expression`-Wert nur einmal vorkommen.
- `split`: `test` nur für S1.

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
