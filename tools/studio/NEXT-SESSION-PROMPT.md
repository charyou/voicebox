# Folgeprompt: Studio-Companion und eigenständige Paketgrenze

Kopiere den Text unter der Trennlinie vollständig in eine neue Session.

---

Arbeite im Repository `G:\_Development\Github\voicebox`.

Befolge die automatisch geladenen Repository-Anweisungen. Lies vor der
Implementierung vollständig:

- `HANDSOFF.md`
- `tools/studio/HANDOFF.md`
- `tools/studio/SEPARATION-RELEASE-MCP-PLAN.md`

Prüfe danach Arbeitsbaum, Branch, Remotes und Diff gegen `upstream/main`.
Bewahre alle Benutzeränderungen. Verifiziere wechselhafte Remote-Fakten nur
durch Fetch, wenn dafür Freigabe besteht; lokale Tracking-Refs als solche
kennzeichnen.

## Bestätigter Ausgangspunkt

Priority A ist in `6cbe967` implementiert: schema-v1 Capabilities,
konservativer Baseline-Fallback, Enhanced-Aktivierung, UI-Degradation,
versionierte Podcast-Verträge und kurze Contract-Tests. Reimplementiere diese
Grenze nicht.

Baseline/enhanced beschreibt beobachtbares HTTP-Verhalten, nicht Fork-Name,
ROCm/CUDA/CPU oder GPU-Vendor. Der aktuelle Vertrag ist route-/buildbezogen und
beweist nicht, dass jedes gewählte Engine/Profil jede Route unterstützt.
Voicebox bleibt der einzige TTS-Modellserver.

Studio ist bereits ein HTTP-only Client ohne Modellbesitz, aber noch nicht
physisch eigenständig auslieferbar: React teilt sich App-Paket und Vite-Build,
der Launcher kennt Monorepo-/Backendpfade, und durable Podcast-Komposition liegt
noch im Fork-Backend.

## Ziel

Beginne Priority B an der Paket- und Ownership-Grenze, nicht beim MCP-Tool:

1. Definiere/scaffolde einen kleinen loopback-only Studio Companion, der ohne
   TTS-, Torch-, ROCm- oder Modellabhängigkeiten importiert und getestet werden
   kann.
2. Mache Static-Serving, Voicebox-API-Ziel und Proxy/Supervisor-Konfiguration so
   explizit, dass Studio später außerhalb des Monorepos paketiert werden kann.
3. Lege Companion-Interfaces für Studio-spezifische durable Podcast-Jobs und
   Composition/Export an. Behalte die heutigen Fork-Routen zunächst als
   Enhanced-Adapter; führe keine riskante Big-Bang-Migration durch.
4. Trenne Tests nach Ownership: Companion-Tests beim Companion,
   Frontend-Vertragstests unter `app/tests`, Voicebox-/ROCm-/Engine-Tests im
   Backend. Dupliziere weder Podcast-Domäne noch TTS-Logik.
5. Erst wenn diese Grenze fokussiert grün ist, füge read-only Podcast-Ressourcen
   und `get_podcast_writer_handoff` hinzu. Das Ergebnis enthält Series Bible,
   Episode Brief, Gäste, Topic-Modus, freigegebene Kontextreferenzen,
   Continuity und Ausgabeformat, aber keine lokalen Profil-IDs oder
   Maschinenpfade.

`submit_podcast_script`, Rendering-/Remix-/Export-MCP-Mutationen,
Remote-Exposition, Browser-Extension-Rechte und echtes Audiostreaming bleiben
außerhalb dieser Session.

## Architekturregeln

- Voicebox-Server besitzt Modelle, Profile/Samples, Generation, History,
  Inferenzqueue, Runtime-Telemetrie und engine-spezifisches Batching.
- React Studio besitzt UI und Browser-Drafts.
- Companion darf Studio-spezifische Persistenz, Orchestration, vorhandene WAV-
  Komposition, lokales Supervision/Proxying und Studio MCP besitzen, bleibt aber
  reiner HTTP-Client des Voicebox-Servers.
- Stock Voicebox muss weiterhin sinnvoll als Baseline funktionieren; Fork-
  Funktionen werden ausschließlich über Capabilities aktiviert.
- Keine Vendor-/Versionsheuristik und keine Behauptung, ein vorhandener
  Serverendpunkt gelte automatisch für jedes Engine/Profil.
- Ein Studio-Build beziehungsweise HTTP-only Betrieb ist noch kein Beweis für
  eine eigenständige Distribution. Paketpfade, Konfiguration, Assets,
  Abhängigkeiten und Tests müssen die Grenze belegen.

## Grenzen und Tests

Dies ist eine no-GPU-Aufgabe. Keine Modelle, Audiodaten, Generierungen,
Benchmarks, Downloads, breiten ROCm-Tests oder Änderungen an Qwen-Graph,
Runtime oder Benchmarking. Kein Reset, Push, PR, Löschen fremder Arbeit oder
externe/destruktive Aktion ohne Freigabe.

Nutze kurze vorhandene Tests. Mindestens:

```powershell
cd app
npm run test:studio-contracts
npm run typecheck
npm run lint
npm run build
```

Falls `app/dist` weiterhin gesperrt ist, dokumentiere Besitzer/Fehler und prüfe
denselben Build zusätzlich in einem ignorierten alternativen Ziel. Für Python-
Änderungen fokussierte Companion-/Studio-Tests und Ruff auf allen berührten
Dateien; initialisiere kein Modell. Trenne Tests, Typprüfung, Lint und Build im
Bericht. Abschließend `git diff --check` und byte-identische
`AGENTS.md`/`CLAUDE.md` prüfen.

## Dokumentation ist Definition of Done

Vor dem finalen Handoff:

1. `HANDSOFF.md`: bestätigte Fakten, Annahmen und korrigierte Fehlannahmen,
   ausgeführte/nicht ausgeführte Tests, Resultate, Dateien, Risiken, exakt eine
   nächste Aktion.
2. `tools/studio/HANDOFF.md`: Ownership-/Paketentscheidungen, validierte Flows,
   Fehlerursachen und reale MCP-Oberfläche.
3. Separation-Plan: Priority-B-Status, echte Companion-/MCP-Grenze und offene
   Release-Gates.
4. `Changelog_Fork.MD`: neue Session; nur die neuesten drei detailliert.
5. `CHANGELOG.md`: bei user-sichtbarer Releaseänderung den generierten
   `[Unreleased]`-Abschnitt über den `draft-release-notes`-Workflow aktualisieren
   oder ausdrücklich dokumentieren, warum keine Änderung nötig ist.
6. `ROADMAP-STATUS.md` nur bei echter neuer Phase-Evidenz/Reihenfolge ändern.
   `AGENTS.md`/`CLAUDE.md` nur bei einem neuen dauerhaften Vertrag und dann
   byte-identisch ändern.

Der finale Bericht beginnt mit dem Ergebnis und trennt anschließend:
Architekturwirkung, tatsächlich eigenständige versus weiterhin gekoppelte
Teile, Baseline/Enhanced-Verhalten, Tests und offene Risiken. Keine Streaming-,
Performance-, Remote-Kompatibilitäts- oder Standalone-Claims ohne Evidenz.
