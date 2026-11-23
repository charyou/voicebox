# Referenz-Samples für Expressivität — Auftrag an den Owner

Stand 2026-11-23 (Session 23). Adressat: Owner. Zweck: ≈ 10 Minuten Audio aus dem
Best-in-Class-Referenzsystem so erzeugen, dass sie für **vier** Experimente
gleichzeitig taugen. Hintergrund und Ergebnisse: `LEARNINGS.md` L-2026-11-27 ff.,
Harvest `docs/harvest/2026-11-23-session-23.md`. Werkzeug:
`backend/benchmarks/expressive_probe.py` (`ingest`, `steer`, `offset`, `lora`).

## Wofür die Clips gebraucht werden

| # | Experiment | Was es von den Daten braucht |
|---|---|---|
| 1 | **Codec-Gate**: Kann der Qwen-12-Hz-Codec Schreien/Weinen/Lachen/Flüstern überhaupt abbilden? (Encode → Decode → Vergleich) | jeden expressiven Clip, sauber und trocken |
| 2 | **Kontrast-Paare** für Activation-Steering (H32) und Delivery-Offsets im Speaker-Slot (H34): Differenz „expressiv − neutral" | **dieselbe Stimme, derselbe Text, einmal neutral, einmal expressiv** |
| 3 | **Inline-Tag-LoRA** (H36): „[tag] Text" löst die Delivery aus, auch mitten im Satz | exakter Text inkl. Tags, Wechsel innerhalb eines Skripts |
| 4 | **Intensitäts-Achse**: lässt sich eine Richtung skalieren (gereizt → wütend → schreiend)? | drei Stufen derselben Emotion auf demselben Text |

Der wichtigste Punkt ist Nr. 2: **Paare**. Ein expressiver Clip ohne neutrales
Gegenstück derselben Stimme mit demselben Text ist für Steering/Offsets nur halb
so viel wert. Die Sätze in Block A/E sind deshalb inhaltlich bewusst neutral —
der Ausdruck soll aus der Delivery kommen, nicht aus den Wörtern.

## Technische Vorgaben

- **Zwei Stimmen, durchgehend dieselben**: eine weibliche (`f1`) und eine
  männliche (`m1`), beide mit sauberem Deutsch. Wenn das Referenzsystem Stimmen
  klonen kann, sind unsere eigenen synthetischen Stimmen ideal (Emma `55837816`
  als `f1`, Jakob `658fcad1` als `m1`): dann bleibt die Identität zwischen
  Teacher und unserem Modell konstant. Sonst zwei Standardstimmen des Systems.
- Ein Clip pro Datei, WAV (oder FLAC), mono, 24 kHz oder höher, ohne Musik, Hall,
  Atmo oder Effekte. Spitzenpegel ≤ −1 dBFS (Schreien darf nicht clippen).
  Stille am Anfang/Ende ≤ 0,3 s.
- Gleiche Systemeinstellungen für alle Clips (Modell, Stabilität/Stil o. Ä.);
  falls das System streut: höchstens zwei Versuche, den saubereren behalten.
- Bitte per Ohr prüfen, dass der Ausdruck **echt** ist: Flüstern = stimmlos (kein
  leises Sprechen), Schreien = maximale Lautstärke und Anspannung, Weinen =
  hörbares Schluchzen/Brechen der Stimme, Lachen = echtes Lachen im Sprechen.
- Dateiname: `{stimme}_{block}{nr}_{ausdruck}[_i{stufe}].wav`,
  z. B. `f1_A2_whisper.wav`, `m1_B1_anger_i3.wav`.
- Ablage: `data/research/expressive-reference/batch-01/` (liegt unter dem
  git-ignorierten `data/`), zusammen mit `manifest.csv` (Schema unten).
- Die Tag-Namen unten sind generisch. Bitte die Entsprechung des Referenzsystems
  verwenden und den **tatsächlich eingegebenen Prompt** in die Spalte `prompt`
  schreiben.

## Die Clips (94 Stück, ≈ 9,8 Minuten)

### Block A — Kernpaare Deutsch (4 Texte × 5 Ausdrücke × 2 Stimmen = 40 Clips, ≈ 4 min)

| Nr. | Text | Split |
|---|---|---|
| A1 | Der Zug nach Hamburg fährt heute um sieben Uhr vierzig von Gleis drei ab. | train |
| A2 | Auf dem Tisch in der Küche liegen noch die Schlüssel und der Brief von gestern. | train |
| A3 | Wir treffen uns morgen um neun vor dem Eingang und gehen dann gemeinsam hinein. | train |
| A4 | Im Keller stehen noch zwölf Kisten, die bis Freitag nach oben getragen werden müssen. | **test** |

Jeden Text mit jeder Stimme in fünf Fassungen:

| `expression` | Vorgabe |
|---|---|
| `neutral` | ruhig, sachlich, ohne Tag |
| `whisper` | durchgehend echtes, stimmloses Flüstern |
| `scream` | durchgehend geschrien, maximale Intensität |
| `cry` | weinend gesprochen, Schluchzen, brechende Stimme |
| `laugh` | lachend gesprochen, mit echtem Lachen im Satz |

### Block B — Intensitätsleiter (1 Text × 7 Fassungen × 2 Stimmen = 14 Clips, ≈ 1,5 min)

B1: „Du hast mir versprochen, dass du pünktlich bist, und jetzt stehe ich wieder allein hier."

| Datei-Suffix | `expression` | `intensity` | Vorgabe |
|---|---|---|---|
| `neutral` | neutral | 0 | sachlich |
| `anger_i1` | anger | 1 | leicht gereizt |
| `anger_i2` | anger | 2 | deutlich wütend, laut |
| `anger_i3` | anger | 3 | außer sich, schreiend |
| `sadness_i1` | sadness | 1 | bedrückt, leise |
| `sadness_i2` | sadness | 2 | den Tränen nahe, Stimme zittert |
| `sadness_i3` | sadness | 3 | hemmungslos schluchzend |

### Block C — Wechsel innerhalb eines Skripts (4 Skripte × 2 Stimmen = 8 Clips, ≈ 1,6 min)

`expression` = `switch`. Die Tags markieren den Wechselpunkt.

- C1: `[neutral] Ich wollte dir nur kurz etwas sagen. [whisper] Aber bitte erzähl es niemandem weiter. [scream] Und komm ja nicht wieder zu spät!`
- C2: `[laugh] Das glaubst du mir nie, was heute passiert ist! [neutral] Na gut, ich erzähle es dir von Anfang an.`
- C3: `[cry] Ich kann einfach nicht mehr, es ist alles zu viel. [neutral] Entschuldige. Es geht schon wieder.`
- C4: `[scream] Raus hier, sofort! [whisper] Sie dürfen uns auf keinen Fall hören. [neutral] So, jetzt sind wir sicher.`

### Block D — Nonverbale Ereignisse (6 Sätze × 2 Stimmen = 12 Clips, ≈ 0,8 min)

`expression` = `event`.

- D1: `[laughs] Nein, wirklich, das ist mir noch nie passiert.`
- D2: `Und dann ist er einfach, [laughs] einfach ins Wasser gefallen.`
- D3: `[sobs] Ich habe so lange darauf gewartet.`
- D4: `[sighs] Na schön, dann machen wir es eben noch einmal.`
- D5: `[gasps] Hast du das gerade auch gehört?`
- D6: `[screams] Vorsicht, hinter dir!`

### Block E — Englisch, Transfer-Test (2 Texte × 5 Ausdrücke × 2 Stimmen = 20 Clips, ≈ 1,8 min)

Dieselben fünf Ausdrücke wie Block A.

| Nr. | Text | Split |
|---|---|---|
| E1 | The train to Hamburg leaves at seven forty from platform three today. | train |
| E2 | There are still twelve boxes in the basement that need to go upstairs by Friday. | **test** |

### Wenn die Zeit knapp ist: Minimal-Set (≈ 3 min)

Block A nur mit A1, A2 und A4 (30 Clips). Damit laufen Codec-Gate, Steering und
Offsets; Intensität, Wechsel und Ereignisse folgen später.

## manifest.csv

UTF-8, eine Zeile pro Clip:

```csv
file,voice,language,text,expression,intensity,pair_id,split,prompt
f1_A1_neutral.wav,f1,german,"Der Zug nach Hamburg fährt heute um sieben Uhr vierzig von Gleis drei ab.",neutral,0,A1,train,"Der Zug nach Hamburg …"
f1_A1_whisper.wav,f1,german,"Der Zug nach Hamburg fährt heute um sieben Uhr vierzig von Gleis drei ab.",whisper,3,A1,train,"[whispers] Der Zug nach Hamburg …"
m1_B1_anger_i2.wav,m1,german,"Du hast mir versprochen, dass du pünktlich bist, und jetzt stehe ich wieder allein hier.",anger,2,B1,train,"[angry] Du hast mir …"
f1_C1_switch.wav,f1,german,"Ich wollte dir nur kurz etwas sagen. Aber bitte erzähl es niemandem weiter. Und komm ja nicht wieder zu spät!",switch,,C1,train,"Ich wollte dir … [whispers] Aber bitte … [shouting] Und komm ja …"
```

- `text`: nur die gesprochenen Wörter, ohne Tags (Grundlage für ASR-Prüfung).
- `prompt`: exakt, was ins Referenzsystem eingegeben wurde, inkl. Tags.
- `pair_id`: Textnummer (A1 … E2). Zeilen mit gleicher `voice` + `pair_id` bilden
  mit ihrer `neutral`-Zeile ein Paar.
- `language`: `german` oder `english`. `split`: `train` oder `test` (A4, E2).

## Was danach passiert

```powershell
backend\venv-rocm714\Scripts\python.exe -m backend.benchmarks.expressive_probe ingest --folder data\research\expressive-reference\batch-01
backend\venv-rocm714\Scripts\python.exe -m backend.benchmarks.expressive_probe steer  --expression scream --source reference
backend\venv-rocm714\Scripts\python.exe -m backend.benchmarks.expressive_probe offset --expression scream --source reference
backend\venv-rocm714\Scripts\python.exe -m backend.benchmarks.expressive_probe lora   --expression scream --source reference
backend\venv-rocm714\Scripts\python.exe -m backend.benchmarks.expressive_probe evaluate
```

`ingest` schreibt zuerst den Codec-Round-Trip-Bericht (`ingest-report.json`) und
eine Hörseite: Wenn der Codec einen Ausdruck schon beim reinen Encode/Decode
nicht wiedergibt, ist dieser Ausdruck mit dem Qwen-Codec nicht erreichbar, und
kein Fine-Tuning des Talkers kann das ändern — das wissen wir dann nach Minuten.
Die Hybrid-Gewichte bleiben unverändert; gelernt werden nur kleine Zusatzdateien
(Steering-Richtungen, Slot-Offsets, LoRA-Faktoren).

## Rechtlicher Hinweis

Die Nutzung der generierten Audios für Training/Fine-Tuning stützt sich auf die
vom Owner genannte ausdrückliche Freigabe des Referenzsystems. Mehrere
Open-Weight-Alternativen verbieten genau das (Higgs Audio v3, Fish S2 Pro; geprüft
2026-11-23) und sind deshalb nur Benchmark, kein Teacher.
