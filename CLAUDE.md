# CLAUDE.md

Nomo is a university project: text prompt → 3D CAD model built only from parametric **templates**
(the AI picks templates + parameters, never writes geometry). See `docs/Spec.md` for the target
design (templates, instances, validation, build123d geometry, STEP export). The AI returns a
model (list of instances); the server validates it, builds it with build123d and serves STL,
STEP and a mesh for the 3D view. Optional "free geometry": the AI writes build123d code instead.

## Commands

Use uv (Python 3.13, `.python-version`). Always pass `--locked`.

```sh
uv sync --locked                                   # install
uv run --locked uvicorn main:app --reload          # web app at http://127.0.0.1:8000
uv run --locked python cli.py "Describe a design"  # CLI, writes reply to output/response.text
uv run --locked pytest                             # tests
uv run --locked pytest tests/test_api.py::test_prompt_endpoint_returns_valid_json_contract
uv run --locked ruff check . && uv run --locked ruff format --check .
npm ci && npm run format:check                     # Prettier for static/ (npm run format to fix)
```

CI (`.github/workflows/ci.yml`) runs Docker build + smoke test, ruff + Prettier, then pytest.
All must pass. Run ruff format and Prettier before committing.

## Code style

Write readable Python: full descriptive names (no abbreviations like `cfg`, `s`, `e`), no
one-liners that pack several steps (tuple assignments, nested calls, dense comprehensions) —
use one named intermediate variable per step.

## Layout

- `main.py` — FastAPI app. `POST /api/prompt` builds the system prompt, calls `call_llm` in a
  thread, validates and builds the answer (at most 10 AI calls, at most 3 repairs of a model
  that breaks templates), returns `PromptResponse`. `GET /api/model/{stl,step,mesh}` serve the
  last built model (one per server). Serves `static/` and `/` → `static/index.html`.
- `templates/` — one JSON file per template (`box`, `sphere`, `cylinder`); file name = `id`.
  `geometry` is a build123d expression over the parameters with the origin at (0, 0, 0);
  `base` inherits another template. Add a template by adding a file, no code change.
- `catalog.py` — `load_catalog` (templates + `base` resolution), `Instance`, `instantiate_model`
  (defaults, ranges, rules → `ModelValidationError`), `build_system_prompt`, `parse_answer`.
- `layout.py` — build123d: `generate_layout` places template instances (rotation about fixed
  X, Y, Z), `execute_build123d_code` runs the AI's free geometry in a restricted namespace
  (build123d.__all__ without file access, no modules, no `_` attributes). `Layout` exports
  STL, STEP and per-part meshes.
- `cli.py` — argparse CLI: same system prompt and provider, prints the raw answer.
- `llm/` — providers behind `LLMProvider.call(system_prompt, user_prompt) -> str`, picked in
  `llm/call.py:get_provider`: entries with `"type": "cli"` → `cli_provider.py` (runs an AI CLI
  like `claude -p` / `codex exec` / `copilot -s` in an empty temp dir, prompt on
  stdin or in place of `{prompt}`, `--model`, `effort-arguments`); `openrouter` →
  `openrouter.py` (raw `urllib`, no SDK; the only API); `mock` → a fixed valid box answer;
  any other name raises. `llm/call.py` also has `load_config`, `setting` and `load_environment`.
- `static/` — plain HTML/CSS/JS, no build step. `app.js` posts to `/api/prompt` and draws
  `/api/model/mesh` with three.js (`createViewer`).
- `docs/` — spec, proposal, stories, presentation, wireframes. Not shipped in Docker.

## Config (`config.json`)

- `provider` selects the active provider; `providers.<name>` holds `model`, `effort`, and
  `type: cli` + `command` + `effort-arguments` (CLIs) or `api_key` + `base-url` (OpenRouter).
  `NOMO_PROVIDER` and the per-provider `NOMO_<PROVIDER>_MODEL` / `NOMO_<PROVIDER>_EFFORT`
  (e.g. `NOMO_CLAUDE_CODE_MODEL`, see `llm/call.py:provider_variable_name`) in env/`.env`
  override them. They name the provider so a preset switch never leaks another AI's model.
- Keys accept both `kebab-case` and `snake_case` (`system-prompt` / `system_prompt`) — read
  them with `llm.call.setting`, which checks both.
- `api_key` is an **env var name** (e.g. `OPENROUTER_API_KEY`), never the key itself.
  Keys live in `.env` next to `config.json` (git-ignored; `load_environment` reads it per call
  into a dict, never into `os.environ`; shell variables win). Committed `.env.<provider>`
  presets only set `NOMO_PROVIDER`; pick one with `cli.py --env-file` / `uvicorn --env-file` (it wins over `.env`, `.env` still supplies
  keys). Add a new preset to the `!.env.<name>` list in `.gitignore`. Never commit real keys.
- `OPENROUTER_MODEL` (env/`.env`) is the older name of `NOMO_OPENROUTER_MODEL`.
- OpenRouter: free models only.
- AI CLIs (`claude-code`, `codex`, `copilot`) must be installed, on `PATH` and
  signed in; no key.

## API contract

`PromptResponse` serializes `schema_version` as **`schema-version`** (alias, `"1.00"`).
`PromptRequest` carries the design so far: `conversation`, `current_model`, and `current_code`
(free geometry). The frontend sends only completed exchanges as `conversation`.
Tests in `tests/test_api.py` pin the response fields and the DOM element ids in `index.html` —
update `EXPECTED_DOM_ELEMENT_IDS` if you rename/remove ids the frontend depends on.

## Tests

- Tests must not hit the network: monkeypatch `main.call_llm(system_prompt, user_prompt)`, use a fake CLI (see
  `tests/test_cli_provider.py`), or the mock provider via a temp config.
- Live test against a real provider is opt-in:
  `NOMO_LIVE_PROVIDER=claude-code uv run --locked pytest -m integration`.

## Dependencies

Declare in `pyproject.toml`, lock with `uv lock`, commit `uv.lock`.
