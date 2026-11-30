# Refactoring Report

30 November 2026 · Branch `refactoring_two` · Base `13c0eed` · [Deutsche Fassung](Refactoring-Report.md)

## Starting point

After the first iteration Nomo worked, but it had grown step by step. Geometry existed twice
(Python and JavaScript), a hand-written STL/STEP generator sat next to build123d, classes and
prompts were near-identical copies, and some functions were only used by tests. The goal was
to keep every feature, fix bugs and make the code smaller.

Approach: read the whole codebase, wrote a list of bugs and a plan, settled three decisions
with the team (see below), then implemented it in four commits, checking pytest, ruff and
Prettier after each step.

## Results in numbers

| File                                          |   Before |    After |
| --------------------------------------------- | -------: | -------: |
| `layout.py`                                   |     1062 |      303 |
| `catalog.py`                                  |      658 |      457 |
| `main.py`                                     |      358 |      285 |
| `cli.py`                                      |      108 |       90 |
| `llm/` (call, openrouter, mock, cli_provider) |      501 |      437 |
| `static/app.js`                               |      988 |      674 |
| `static/style.css`                            |      854 |      836 |
| `static/index.html`                           |      308 |      309 |
| **Production code in total**                  | **4837** | **3391** |
| `.gitignore`                                  |      449 |       35 |

Tests: 140 passed before, 141 passed after (1 live test is skipped without
`NOMO_LIVE_PROVIDER`). The test files shrank from 2658 to 1906 lines because the checks of
the hand-written STL/STEP format (`test_file_validation.py`) are gone. Their core (STL is
readable, STEP holds 5 solids, coordinates inside the bounding box) now lives in
`tests/test_layout.py`.

## Bugs fixed

| #   | Severity | Bug                                                                                                                                                                                                                                                          | Fix                                                                                                                                                                                                                             |
| --- | -------- | ------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------ | ------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------- |
| F1  | critical | The AI's free geometry code could run any shell command on the server through `build123d.os.system(...)` and write and read files through `export_stl`/`import_step`. Reproduced. Since the user steers the AI with the prompt, any user could run commands. | The namespace is an allowlist from `build123d.__all__` without file functions and without modules; `import build123d` returns only those names; attributes starting with `_` are blocked. Regression test for every known path. |
| F2  | high     | The `mock` provider answered with text instead of JSON; the web app always showed an error after 10 attempts.                                                                                                                                                | The mock answers with valid JSON (a 100 mm box), so the app runs without any AI access.                                                                                                                                         |
| F3  | medium   | Template geometry existed twice (Python and JS) and differed; unknown templates silently became a box.                                                                                                                                                       | Geometry only on the server; the viewer draws the server's meshes.                                                                                                                                                              |
| F4  | medium   | With free geometry, refining lost the context (the code was not sent back, and the prompt lacked "return the complete model").                                                                                                                               | The frontend sends `current_code`; the shared prompt has the rule for both modes.                                                                                                                                               |
| F5  | medium   | `POST /api/model/stl` and `POST /api/model/step` returned HTTP 500 for an invalid model and were unused.                                                                                                                                                     | Endpoints removed.                                                                                                                                                                                                              |
| F7  | low      | Error messages ended up in the conversation as AI answers and were sent to the AI with the next prompt.                                                                                                                                                      | Only completed question-answer pairs become context.                                                                                                                                                                            |
| F8  | low      | Templates were loaded twice (prompt at import, validation per call), so a new template was missing from the prompt until a restart.                                                                                                                          | One loader, per request.                                                                                                                                                                                                        |
| F9  | low      | OpenRouter logged a prefix of the API key on every call.                                                                                                                                                                                                     | `print` removed.                                                                                                                                                                                                                |
| F10 | low      | Rule violations were reported to the AI as "JSON schema errors".                                                                                                                                                                                             | One neutral repair message with the actual error.                                                                                                                                                                               |
| F11 | low      | `config.json` was read twice per request; `.env` was written into `os.environ` (global state plus a lock).                                                                                                                                                   | The environment is read as a dict and passed on, never written into `os.environ`.                                                                                                                                               |

Not fully fixed (on purpose, marked with `ponytail:` in the code):

- **F6:** Free geometry code runs without a timeout; an endless loop blocks a worker thread. A
  real timeout needs a separate process (2–9 s build123d import per call). Needed as soon as
  Nomo is publicly reachable.
- There is one current model per server (`active_layout`); two browser tabs share the
  downloads. For several users at once the model would have to be referenced by an id in the
  response.

## Team decisions

1. **The API contract stays as it is.** `message`, `type` and `prompt` are redundant but stay
   in `PromptResponse` for now.
2. **Box rules removed.** `length/width/height > 10` were a leftover and contradicted `min: 1`
   and the spec example. A 5 mm box is valid again.
3. **Repair attempts as in the spec.** At most 10 AI calls in total and at most 3 repairs of a
   model that breaks templates. After that the user sees the violations and the previous model
   stays.

## Architecture: before and after

| Area                | Before                                              | After                                                                                             |
| ------------------- | --------------------------------------------------- | ------------------------------------------------------------------------------------------------- |
| Template geometry   | `if` chains in `layout.py` and `app.js`             | Data-driven: a `geometry` field in the template JSON (a build123d expression)                     |
| Geometry and export | Hand-written mesh, STL and STEP generator           | build123d (`Rotation(..., Extrinsic.XYZ)` meets the spec's rotation example)                      |
| Layouts             | `ModelLayout` and `FreeGeometryLayout`              | One `Layout` class around a build123d compound                                                    |
| 3D view             | Templates rebuilt in JS, free geometry via STL text | Always `GET /api/model/mesh`, one mesh per part                                                   |
| Request flow        | Everything in the endpoint                          | `build_answer()` turns the AI answer into model and layout; the endpoint handles retries and HTTP |
| Configuration       | `os.environ` plus tracking and a lock               | Plain functions: `load_config`, `load_environment` → `get_provider(config, environment)`          |
| Providers           | Strategy pattern (`LLMProvider`)                    | Unchanged, it fits                                                                                |

Deliberately not introduced: DI container, factory classes, repository pattern. They would
be overhead at this project size.

## Changes per module

**`layout.py`**

- New: `build_instance` evaluates a template's `geometry` expression, rotates about the fixed
  X, Y and Z axes and moves it to `position`; `generate_layout` builds the whole model.
- `Layout` provides `solid_count`, `bounding_box()`, `to_stl()`, `to_step()` (parts named after
  the instance id) and `to_mesh()`.
- `execute_build123d_code` only accepts `result` or `part` (instead of seven names plus a
  backwards search through the namespace).
- Removed: `BoundingBox`, `Triangle`, `PlanarFace`, `SolidGeometry`, `transform_point`, the
  three mesh builders, `generate_step_content`.

**`catalog.py`**

- `ModelInstance` and `TemplateInstance` (identical) → `Instance`; `LLMResponse` → `AIAnswer`.
- `load_templates` and `load_template_catalog` → `load_catalog`, including `geometry`
  inheritance through `base` and an error for a missing geometry.
- `instantiate_model` only works with `Instance` (no `dict` branch) and reports every
  violation of the model.
- Two near-identical instruction texts → one text plus an optional free geometry section.
- Removed (only used by tests): `Template.instantiate`, `parse_reply`,
  `build_free_geometry_system_prompt`.

**`main.py`**

- `PromptRequest.current_model` is typed (`list[Instance]`); `current_code` is new.
- New endpoint `GET /api/model/mesh`; exports run in a thread.
- Removed: the "AI not implemented" placeholder response, the POST export endpoints,
  `free-geometry-system-prompt` in `config.json`.

**`llm/`**

- `call.py`: `setting()` reads kebab-case and snake_case; `load_environment` returns a dict
  (`.env` < `--env-file` < shell); `get_provider(config, environment)`.
- `openrouter.py`: `api_key` is only the name of a variable. Removed: raw `sk-` keys in the
  config, stripping of `Bearer` and quotes, the `MOCK` special case and the key logging. A
  missing `choices` raises a clear error instead of returning raw JSON.
- `mock.py`: returns valid JSON.

**`cli.py`**: uses `load_config`, `load_environment`, `setting` and the same system prompt as
the web app; its test no longer writes to `output/` in the repository.

**Frontend (`static/`)**

- `createViewer()` wraps three.js (scene, camera, pointer events for mouse, pen and touch
  including pinch zoom), with a fallback when WebGL is missing.
- Table rows via `textContent` (no `innerHTML`, no `escapeHtml`); `remember()` for
  localStorage; the send button toggles a class instead of rebuilding its HTML.
- Errors in the chat show the translated notice and the server's reason; each line has its
  own text direction (an English error in the Arabic interface).
- CSS: removed unused variables (`--primary-hover`, `--shadow-md`, `--success`), `.rule-alert`
  and a duplicate `--assistant-bg`; removed the `?v=6` cache buster (the middleware already
  sets `no-cache`). All DOM ids in `EXPECTED_DOM_ELEMENT_IDS` are kept.

**Templates**: `box`, `cylinder` and `sphere` have a `geometry` field; `box` has no rules
anymore.

**Repository**: `.gitignore` cut down to this project's entries (new: `.DS_Store`,
`htmlcov/`, `.playwright-mcp/`); CLAUDE.md, README (new: "Templates" section, starting with
the mock) and `docs/Spec.md` ("Not yet") updated.

## Verification

- `uv run --locked pytest`: 141 passed, 1 skipped.
- `ruff check`, `ruff format --check`, `npm run format:check`: clean.
- New tests: every spec acceptance example (box volume, rotation (90, 0, 90), table with 5
  solids and 2000 × 900 × 750 mm, `table-top` rule, unknown template/parameter, range limits),
  sandbox escapes, mesh endpoint, repair limit, `current_code` in the prompt.
- Manually in the browser (Playwright), app with the mock and with scripted AI answers: box;
  table of 6 parts in Arabic with one colour per part; STL and STEP download (6 named solids);
  free geometry (torus); repair limit with error message, previous model stays; theme,
  palette and edge toggles; rotating with the pointer. No console errors apart from a missing
  `favicon.ico` (already the case before).
- Not checked locally: the Docker build. CI covers it. Importing the app now takes about 4 s
  locally because build123d loads at startup; the smoke test waits up to 60 s.

## Commits

| Commit    | Content                                              |
| --------- | ---------------------------------------------------- |
| `f44eaeb` | Close the sandbox escape through build123d modules   |
| `10e2da5` | Template geometry with build123d, backend simplified |
| `f096bea` | 3D view from server meshes, frontend tidied          |
| `8ebb2b5` | `.gitignore` trimmed, documentation updated          |

## Open items

- A timeout or process isolation for free geometry code (F6) before Nomo runs publicly.
- One model per user instead of per server once several people work at the same time.
- Decide whether `message`, `type` and `prompt` leave the API contract.
- `favicon.ico` is missing.
