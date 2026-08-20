# Folgeprompt: Studio-Kompatibilität und Podcast-Verträge

Kopiere den Text unter der Trennlinie vollständig in eine neue Session.

---

Arbeite im Repository `G:\_Development\Github\voicebox`.

Befolge die automatisch geladenen Repository-Anweisungen. Lies vor der
Implementierung vollständig:

- `HANDSOFF.md`
- `tools/studio/HANDOFF.md`
- `tools/studio/SEPARATION-RELEASE-MCP-PLAN.md`

Prüfe danach Arbeitsbaum, Branch und Diff gegen `upstream/main`. Bewahre alle
vorhandenen Benutzeränderungen.

## Ziel

Implementiere Priority A aus dem Separation-Plan: eine nachweisbare
Baseline-/Enhanced-Kompatibilitätsgrenze für Voicebox Studio sowie versionierte
Podcast-Verträge. Wenn Priority A vollständig getestet ist und noch Zeit
bleibt, scaffoldest du den read-only Podcast-MCP-Writer-Handoff.

Ein Studio-Build muss Stock-Voicebox ehrlich degradieren und Fork-Funktionen
per Capabilities aktivieren. Voicebox bleibt der einzige TTS-Modellserver.

## Erforderliche Umsetzung

### 1. Capabilities und Client-Adapter

1. Gleiche `app/src/studio/api.ts` erneut mit `upstream/main` ab und definiere
   den versionierten `VoiceboxServerCapabilities`-Vertrag aus dem Plan.
2. Liefere ihn an einem kleinen fork-spezifischen read-only Endpunkt aus.
   Verändere Core-Routen nicht unnötig.
3. Behandle 404 älterer Server durch sichere read-only Probes konservativ als
   Baseline. Keine Vendor-/GPU-/Versionsheuristik. `true_audio_streaming` bleibt
   `false`, weil `/generate/stream` ein fertiges WAV chunked.
4. Kapsele Baseline/Enhanced im API-Client. Zeige `Disconnected`, `Voicebox
   baseline` oder `Voicebox enhanced`; unsupported Aktionen müssen vor dem
   Klick deaktiviert oder sicher ersetzt sein.
5. Erhalte den vollständigen Fork-Flow ohne zweiten Frontend-Build.

### 2. Versionierte Podcast-Verträge

Definiere serialisierbare Verträge für:

- Format Preset
- Series Bible
- Guest Dossier
- Episode Brief
- Writer Handoff
- Imported Script
- Durable Job Snapshot

Verwende vorhandene Typen/Parser und keine parallele Podcast-Domäne. Regeln:

- Series Bible enthält wiederverwendbares Format, Worldbuilding, Hosts,
  Tonalität, Regeln und Continuity.
- Gäste und Themen sind episode-spezifisch; Guest Dossiers dürfen
  wiederverwendbar sein.
- Topic-Modi sind `fixed`, `guided` und `exploratory`. `guided` und
  `exploratory` benötigen einen Topic-Auswahlpunkt vor dem Skript.
- Writer Handoff und Imported Script enthalten keine lokalen Voicebox-
  Profil-IDs. Diese erscheinen erst im lokalen Production Cast.
- Verträge besitzen Schema-Version, stabile IDs und definierte Validierung/
  Migration, aber keine Maschinenpfade.
- Browser-State hält Drafts; Backend/Companion bleibt bei Jobs maßgeblich.

### 3. Optional: Podcast MCP

Beginne erst, wenn die vorherigen Punkte implementiert und grün sind.

Scaffolde eine HTTP-only Studio-/Companion-MCP-Schicht ohne TTS-Abhängigkeiten:
zunächst nur read-only Ressourcen und `get_podcast_writer_handoff`. Der Aufruf
liefert Series Bible, Episode Brief, Gäste, Topic-Modus, freigegebene
Kontextreferenzen, Continuity und Ausgabeformat ohne lokale Profil-IDs.

`submit_podcast_script` ist nur im Scope, wenn Parser, Validierung und
Idempotenz fertig getestet werden. Rendering-, Remix- und Export-Mutationen,
Remote-Exposition, Browser-Extension-Rechte und echtes Audiostreaming bleiben
außerhalb dieser Session.

## Grenzen und Autorisierung

Dies ist eine no-GPU-Aufgabe: keine langen Generierungen, Benchmarks,
Modelldownloads, breiten ROCm-Tests oder Änderungen an Qwen-Graph/Runtime/
Benchmark. `upstream` bleibt fetch-only; der Aggregate-Branch ist kein PR.

Führe lokale reversible Änderungen und Tests autonom aus. Kein Reset, Löschen
fremder Arbeit, Push, PR oder externe/destruktive Aktion ohne Freigabe. Frage
nur bei materieller Erweiterung von Architektur oder öffentlichem Vertrag.

## Erforderliche Evidenz

Fokussierte Tests müssen mindestens belegen:

- stabile, versionierte Enhanced-Capabilities;
- 404-Fallback in einen konservativen Baseline-Modus;
- keine erfundene Unterstützung bei fehlenden Kernendpunkten;
- korrekte Aktivierung/Deaktivierung von Runtime, Batch und Podcast;
- Writer Handoff mit Series-/Episode-/Guest-Daten ohne lokale Profil-ID;
- Topic-Checkpoint für `guided` und `exploratory`;
- unveränderte Funktion des bestehenden Enhanced-Flows.

Nutze vorhandene Testinfrastruktur; installiere nicht ungeprüft ein großes
Frontend-Testframework. Trenne ausgeführte Tests von reiner Typprüfung.

Mindestens für relevante Änderungen ausführen:

```powershell
cd app
npm run typecheck
npm run lint
npm run build
```

Für Python-Änderungen: fokussierte Studio-Tests und Ruff auf allen berührten
Dateien. Bei defekter venv nutze den dokumentierten kompatiblen Interpreter
oder berichte den Blocker exakt; initialisiere kein Modell.

Abschließend:

```powershell
git diff --check
```

Verifiziere außerdem, dass `AGENTS.md` und `CLAUDE.md` weiterhin byte-identisch
sind.

## Dokumentation vor dem Handoff

Dokumentiere bestätigte Fakten, Tests, Fehlannahmen, Risiken und nächsten Schritt:

1. Separation-Plan: Status, finaler Vertrag/Fallback, echte MCP-Oberfläche und
   offene Release-Gates.
2. Studio-Handoff: Entscheidungen, Verträge, validierte Flows, Fehlerursachen
   und nächste Aktion.
3. `HANDSOFF.md`: neue Session mit Evidenz; keine neue Performanceaussage.
4. `Changelog_Fork.MD`: neue Session oben; nur drei detailliert, die vierte
   komprimieren; keine Modelle, Audiodaten, Secrets oder lokalen Outputs.

Ändere `ROADMAP-STATUS.md` nur bei echter neuer Phase-Evidenz oder geänderter
Reihenfolge. Ändere `AGENTS.md`/`CLAUDE.md` nur bei einem neuen dauerhaft
bindenden Projektvertrag und dann byte-identisch.

## Definition of Done

Priority A ist abgeschlossen, wenn Capability-Erkennung, konservativer
Baseline-Fallback, Enhanced-Aktivierung, UI-Degradation und versionierte
Podcast-Verträge implementiert und fokussiert geprüft sind. Beginne sonst nicht
mit MCP; stoppe an einer sauberen Grenze und dokumentiere den echten Stand.

Der finale Bericht führt zuerst das Ergebnis auf und nennt danach:

- Architekturwirkung und geänderte Dateien;
- tatsächlich funktionierende Baseline- und Enhanced-Funktionen;
- ausgeführte und nicht ausgeführte Tests samt Resultat/Grund;
- verbleibende Risiken und genaue nächste Aktion.

Erfinde keine Streaming-, Performance- oder Kompatibilitätsclaims.
