# Refactoring-Report

30. November 2026 · Branch `refactoring_two` · Basis `13c0eed` · [English version](Refactoring-Report-en.md)

## Ausgangslage

Nach der ersten Iteration war Nomo funktionsfähig, aber schrittweise gewachsen: Geometrie
existierte doppelt (Python und JavaScript), ein eigener STL/STEP-Generator lag neben
build123d, Klassen und Prompts waren fast identisch dupliziert, und einige Funktionen wurden
nur noch von Tests benutzt. Ziel war, alle Features zu erhalten, Fehler zu beheben und den
Code zu verkleinern.

Vorgehen: gesamte Codebase gelesen, Fehlerliste und Plan erstellt, mit dem Team drei
Entscheidungen geklärt (siehe unten), dann in vier Commits umgesetzt und nach jedem Schritt
mit pytest, ruff und Prettier geprüft.

## Ergebnis in Zahlen

| Datei                                         |   Vorher |  Nachher |
| --------------------------------------------- | -------: | -------: |
| `layout.py`                                   |     1062 |      303 |
| `catalog.py`                                  |      658 |      457 |
| `main.py`                                     |      358 |      285 |
| `cli.py`                                      |      108 |       90 |
| `llm/` (call, openrouter, mock, cli_provider) |      501 |      437 |
| `static/app.js`                               |      988 |      674 |
| `static/style.css`                            |      854 |      836 |
| `static/index.html`                           |      308 |      309 |
| **Produktivcode gesamt**                      | **4837** | **3391** |
| `.gitignore`                                  |      449 |       35 |

Tests: vorher 140 bestanden, nachher 141 bestanden (1 Live-Test wird ohne
`NOMO_LIVE_PROVIDER` übersprungen). Die Testdateien sind geschrumpft (2658 → 1906 Zeilen),
weil die Prüfung des eigenen STL/STEP-Formats (`test_file_validation.py`) entfällt. Ihr Kern
(STL lesbar, STEP mit 5 Solids, Koordinaten in der Bounding Box) steckt jetzt in
`tests/test_layout.py`.

## Behobene Fehler

| #   | Schwere  | Fehler                                                                                                                                                                                                                                                                           | Behebung                                                                                                                                                                                                          |
| --- | -------- | -------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------- | ----------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------- |
| F1  | kritisch | Free-Geometry-Code der KI konnte über `build123d.os.system(...)` beliebige Shell-Befehle auf dem Server ausführen und über `export_stl`/`import_step` Dateien schreiben und lesen. Nachgewiesen. Da der Nutzer die KI per Prompt steuert, konnte jeder Nutzer Befehle ausführen. | Namespace ist eine Allowlist aus `build123d.__all__` ohne Datei-Funktionen und ohne Module; `import build123d` liefert nur diese Namen; Attribute mit `_` sind gesperrt. Regressionstest für alle bekannten Wege. |
| F2  | hoch     | Der `mock`-Provider lieferte Text statt JSON; die Web-App zeigte nach 10 Versuchen immer einen Fehler.                                                                                                                                                                           | Mock antwortet mit gültigem JSON (eine 100-mm-Box). Damit läuft die App ohne KI-Zugang.                                                                                                                           |
| F3  | mittel   | Template-Geometrie existierte doppelt (Python und JS) und wich ab; unbekannte Templates wurden still zur Box.                                                                                                                                                                    | Geometrie nur noch auf dem Server; der Viewer zeichnet die Meshes vom Server.                                                                                                                                     |
| F4  | mittel   | Mit Free Geometry ging beim Verfeinern der Kontext verloren (Code wurde nicht zurückgeschickt, Prompt ohne „komplettes Modell zurückgeben“).                                                                                                                                     | Frontend schickt `current_code` mit; gemeinsamer Prompt enthält die Regel für beide Modi.                                                                                                                         |
| F5  | mittel   | `POST /api/model/stl` und `POST /api/model/step` lieferten bei ungültigem Modell HTTP 500 und wurden nicht benutzt.                                                                                                                                                              | Endpunkte entfernt.                                                                                                                                                                                               |
| F7  | niedrig  | Fehlermeldungen landeten als KI-Antwort im Gesprächsverlauf und gingen beim nächsten Prompt an die KI.                                                                                                                                                                           | Nur abgeschlossene Frage-Antwort-Paare werden Kontext.                                                                                                                                                            |
| F8  | niedrig  | Templates wurden doppelt geladen (Prompt beim Import, Validierung pro Aufruf) – neue Templates fehlten bis zum Neustart im Prompt.                                                                                                                                               | Ein Loader, pro Anfrage.                                                                                                                                                                                          |
| F9  | niedrig  | OpenRouter schrieb bei jedem Aufruf ein Präfix des API-Keys ins Log.                                                                                                                                                                                                             | `print` entfernt.                                                                                                                                                                                                 |
| F10 | niedrig  | Regelverstöße wurden der KI als „JSON-Schemafehler“ gemeldet.                                                                                                                                                                                                                    | Eine neutrale Reparatur-Nachricht mit der konkreten Fehlermeldung.                                                                                                                                                |
| F11 | niedrig  | `config.json` wurde pro Anfrage zweimal gelesen; `.env` wurde in `os.environ` geschrieben (globaler Zustand plus Lock).                                                                                                                                                          | Umgebung wird als Dict gelesen und übergeben, nie in `os.environ` geschrieben.                                                                                                                                    |

Nicht vollständig behoben (bewusst, im Code mit `ponytail:` markiert):

- **F6:** Free-Geometry-Code läuft ohne Timeout; eine Endlosschleife blockiert einen
  Worker-Thread. Ein echter Timeout braucht einen eigenen Prozess (2–9 s build123d-Import pro
  Aufruf). Nötig, sobald Nomo öffentlich erreichbar ist.
- Es gibt ein aktuelles Modell pro Server (`active_layout`); zwei Browser-Tabs teilen sich die
  Downloads. Für mehrere Nutzer gleichzeitig müsste das Modell per ID in der Antwort
  referenziert werden.

## Teamentscheidungen

1. **API-Vertrag bleibt unverändert.** `message`, `type` und `prompt` sind redundant, bleiben
   aber vorerst in `PromptResponse`.
2. **Box-Regeln entfernt.** `length/width/height > 10` waren ein Überbleibsel und widersprachen
   `min: 1` und dem Spec-Beispiel. Eine 5-mm-Box ist wieder gültig.
3. **Reparaturversuche laut Spec.** Höchstens 10 KI-Aufrufe insgesamt und höchstens 3
   Reparaturen eines Modells, das Templates verletzt. Danach sieht der Nutzer die Verstöße,
   das bisherige Modell bleibt.

## Architektur: vorher und nachher

| Bereich              | Vorher                                                  | Nachher                                                                                                 |
| -------------------- | ------------------------------------------------------- | ------------------------------------------------------------------------------------------------------- |
| Template-Geometrie   | `if`-Ketten in `layout.py` und `app.js`                 | Datengetrieben: Feld `geometry` im Template-JSON (build123d-Ausdruck)                                   |
| Geometrie und Export | Eigener Mesh-, STL- und STEP-Generator                  | build123d (`Rotation(..., Extrinsic.XYZ)` erfüllt das Rotationsbeispiel der Spec)                       |
| Layouts              | `ModelLayout` und `FreeGeometryLayout`                  | Eine Klasse `Layout` um ein build123d-Compound                                                          |
| 3D-Ansicht           | Templates in JS nachgebaut, Free Geometry über STL-Text | Immer `GET /api/model/mesh`, ein Mesh pro Teil                                                          |
| Request-Ablauf       | Alles im Endpoint                                       | `build_answer()` macht aus der KI-Antwort Modell und Layout; der Endpoint steuert nur Versuche und HTTP |
| Konfiguration        | `os.environ` plus Tracking und Lock                     | Reine Funktionen: `load_config`, `load_environment` → `get_provider(config, environment)`               |
| Provider             | Strategy-Pattern (`LLMProvider`)                        | Unverändert, passt                                                                                      |

Bewusst nicht eingeführt: DI-Container, Factory-Klassen, Repository-Pattern – für diese
Projektgröße wäre das Overhead.

## Änderungen je Modul

**`layout.py`**

- Neu: `build_instance` wertet den `geometry`-Ausdruck eines Templates aus, rotiert um feste
  X-, Y-, Z-Achsen und verschiebt an `position`; `generate_layout` baut das ganze Modell.
- `Layout` liefert `solid_count`, `bounding_box()`, `to_stl()`, `to_step()` (Teile nach
  Instanz-ID benannt) und `to_mesh()`.
- `execute_build123d_code` akzeptiert nur noch `result` oder `part` (statt sieben Namen und
  Rückwärtssuche im Namespace).
- Entfernt: `BoundingBox`, `Triangle`, `PlanarFace`, `SolidGeometry`, `transform_point`, die
  drei Mesh-Builder, `generate_step_content`.

**`catalog.py`**

- `ModelInstance` und `TemplateInstance` (identisch) → `Instance`; `LLMResponse` → `AIAnswer`.
- `load_templates` und `load_template_catalog` → `load_catalog`, inklusive `geometry`-Vererbung
  über `base` und Fehler bei fehlender Geometrie.
- `instantiate_model` arbeitet nur noch mit `Instance` (kein `dict`-Zweig mehr) und meldet alle
  Verstöße des Modells.
- Zwei fast gleiche Instruktionstexte → ein Text plus optionaler Free-Geometry-Abschnitt.
- Entfernt (nur von Tests benutzt): `Template.instantiate`, `parse_reply`,
  `build_free_geometry_system_prompt`.

**`main.py`**

- `PromptRequest.current_model` ist typisiert (`list[Instance]`), neu ist `current_code`.
- Neuer Endpoint `GET /api/model/mesh`; Exporte laufen im Thread.
- Entfernt: Platzhalter-Antwort für „AI not implemented“, POST-Exportendpunkte,
  `free-geometry-system-prompt` in `config.json`.

**`llm/`**

- `call.py`: `setting()` liest kebab- und snake_case; `load_environment` gibt ein Dict zurück
  (`.env` < `--env-file` < Shell); `get_provider(config, environment)`.
- `openrouter.py`: `api_key` ist nur noch der Name einer Variable; entfernt wurden rohe
  `sk-`-Keys in der Config, Bearer- und Anführungszeichen-Bereinigung, der `MOCK`-Sonderfall
  und das Key-Logging. Fehlt `choices`, gibt es einen klaren Fehler statt Roh-JSON.
- `mock.py`: liefert gültiges JSON.

**`cli.py`**: nutzt `load_config`, `load_environment`, `setting` und denselben System-Prompt wie
die Web-App; der Test schreibt nicht mehr nach `output/` im Repository.

**Frontend (`static/`)**

- `createViewer()` kapselt three.js (Szene, Kamera, Pointer Events für Maus, Stift und Touch
  inklusive Pinch-Zoom); Fallback, wenn WebGL fehlt.
- Tabellenzeilen per `textContent` (kein `innerHTML`, kein `escapeHtml`); `remember()` für
  localStorage; der Senden-Button schaltet eine Klasse statt HTML neu zu bauen.
- Fehler im Chat zeigen den übersetzten Hinweis und den Grund vom Server; jede Zeile hat ihre
  eigene Schreibrichtung (englischer Fehler in arabischer Oberfläche).
- CSS: ungenutzte Variablen (`--primary-hover`, `--shadow-md`, `--success`), `.rule-alert` und
  ein doppeltes `--assistant-bg` entfernt; `?v=6`-Cache-Buster entfernt (die Middleware setzt
  bereits `no-cache`). Alle DOM-IDs aus `EXPECTED_DOM_ELEMENT_IDS` sind erhalten.

**Templates**: `box`, `cylinder` und `sphere` haben ein `geometry`-Feld; `box` hat keine
Regeln mehr.

**Repository**: `.gitignore` auf die Einträge dieses Projekts reduziert (neu: `.DS_Store`,
`htmlcov/`, `.playwright-mcp/`); CLAUDE.md, README (neu: Abschnitt „Templates“, Start mit
Mock) und `docs/Spec.md` („Not yet“) aktualisiert.

## Verifikation

- `uv run --locked pytest`: 141 bestanden, 1 übersprungen.
- `ruff check`, `ruff format --check`, `npm run format:check`: sauber.
- Neue Tests: alle Spec-Abnahmebeispiele (Box-Volumen, Rotation (90, 0, 90), Tisch mit 5 Solids
  und 2000 × 900 × 750 mm, `table-top`-Regel, unbekanntes Template/Parameter, Bereichsgrenzen),
  Sandbox-Ausbrüche, Mesh-Endpoint, Reparaturlimit, `current_code` im Prompt.
- Manuell im Browser (Playwright), App mit Mock und mit vorgegebenen KI-Antworten: Box;
  Tisch aus 6 Teilen auf Arabisch mit einer Farbe pro Teil; STL- und STEP-Download (6 benannte
  Solids); Free Geometry (Torus); Reparaturlimit mit Fehlermeldung, altes Modell bleibt;
  Theme-, Paletten- und Kanten-Umschaltung; Drehen per Pointer. Keine Konsolenfehler außer
  einem fehlenden `favicon.ico` (bestand schon vorher).
- Nicht lokal geprüft: Docker-Build. Das übernimmt die CI. Der App-Import dauert jetzt lokal
  etwa 4 s, weil build123d beim Start geladen wird; der Smoke-Test wartet bis zu 60 s.

## Commits

| Commit    | Inhalt                                                |
| --------- | ----------------------------------------------------- |
| `f44eaeb` | Sandbox-Ausbruch über build123d-Module geschlossen    |
| `10e2da5` | Template-Geometrie mit build123d, Backend vereinfacht |
| `f096bea` | 3D-Ansicht aus Server-Meshes, Frontend aufgeräumt     |
| `8ebb2b5` | `.gitignore` gekürzt, Dokumentation aktualisiert      |

## Offene Punkte

- Timeout bzw. Prozess-Isolation für Free-Geometry-Code (F6), bevor Nomo öffentlich läuft.
- Modell pro Nutzer statt pro Server, wenn mehrere Personen gleichzeitig arbeiten.
- Entscheidung, ob `message`, `type` und `prompt` aus dem API-Vertrag entfallen.
- `favicon.ico` fehlt.
