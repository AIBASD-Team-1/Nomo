# Nomo
A Project as part of a University Course

FastAPI backend with a static HTML, CSS and JavaScript web interface.

## Requirements

- Python 3.13 (the shared development and CI version, recorded in `.python-version`).
- [uv](https://docs.astral.sh/uv/getting-started/installation/) for dependency
  management (validated with uv 0.13.7).
- Node.js 24 (recorded in `.node-version`) and npm for frontend formatting checks.
- Docker for building and running the application image.

Run all commands from the repository root. No API keys or external services are
needed for the tests or for trying the app with the `mock` provider (it always
answers with a 100 mm box): `uv run --locked uvicorn main:app --env-file .env.mock`.

## Install dependencies

```powershell
uv sync --locked
```

This creates `.venv` and installs runtime and development dependencies from
`uv.lock`. `pyproject.toml` declares the direct dependencies; `uv.lock` records
the exact resolved versions. Commit both files when changing dependencies.

If an existing `.venv` uses a different Python version, uv may recreate it.
Keep any unrelated tools in a separate environment.

For a runtime-only environment:

```powershell
uv sync --locked --no-dev
```

## Start the application

```powershell
uv run --locked uvicorn main:app --host 127.0.0.1 --port 8000 --reload
```

Open <http://127.0.0.1:8000>. Static files are served directly; there is no
frontend compilation step.

## Tests and quality checks

Run code coverage and create a HTML report.

```powershell
uv run --locked tools/coverage.py
```

Run automatic tests.

```powershell
uv run --locked pytest
uv run --locked ruff check .
uv run --locked ruff format --check .
```

Install the frontend quality tools and check HTML, CSS and JavaScript formatting:

```powershell
npm ci
npm run format:check
```

To apply formatting locally:

```powershell
uv run --locked ruff format .
npm run format
```

`package-lock.json` pins the frontend tool dependencies. Commit it together with
`package.json` when updating these tools. Node.js is only needed for quality
checks; it is not part of the application runtime.

## Docker

```powershell
docker build --tag nomo:local .
docker run --rm --publish 127.0.0.1:8000:8000 nomo:local
```

Open <http://127.0.0.1:8000>. The image installs only locked runtime dependencies,
includes the static files and runs Uvicorn without development reload as a
non-root user. The Docker build context excludes local environments, secrets,
tests and documentation.

## Continuous integration

GitHub Actions runs `.github/workflows/ci.yml` automatically on every push and
on pull requests when opened, reopened or updated with new commits. A branch
with an open pull request therefore gets both a push and a pull-request run.

The jobs run sequentially on clean GitHub-hosted Ubuntu runners:

1. **Build** builds the Docker image and verifies that the container serves the
   application and static files.
2. **Static analysis** runs Ruff lint and formatting checks and Prettier
   formatting checks for HTML, CSS and JavaScript.
3. **Tests** runs pytest and uploads `test-results.xml` as an artifact, including
   when tests fail.

Failures are not ignored: a failed job fails the workflow and prevents later
dependent jobs from running. Results are visible in the pull request's checks.
There is no automatic deployment or image publishing.

To block merging unless CI succeeds, a repository administrator must configure
the **Build**, **Static analysis** and **Tests** checks as required status checks
in the target branch's protection rules or ruleset. This is a GitHub setting,
not something the workflow file enables by itself.

GitHub may require a paid plan to enable these protections for a private
repository. Without required status checks, CI results remain visible but
do not technically prevent merging failed changes.

## Update dependencies

```powershell
uv lock --upgrade
uv sync --locked
uv run --locked pytest
```

Review and commit the resulting lockfile changes. Normal installation uses
`--locked` so an outdated lockfile causes an error rather than an implicit update.

## Templates

Each file in `templates/` is one parametric part; the file name is its `id`. Its
`geometry` is a [build123d](https://build123d.readthedocs.io) expression over the
parameters, with the template origin at (0, 0, 0):

```json
"geometry": "Cylinder(diameter / 2, height, align=(Align.CENTER, Align.CENTER, Align.MIN))"
```

A template with `"base": "<id>"` reuses that template's geometry and parameters and
can narrow ranges or add `rules` and `standards`. Adding a file is enough; no code
changes are needed. See `docs/Spec.md` for the full contract.

## Choose your AI

Nomo works with the AI command line tools of your subscription plan (signed in, no key)
and with the OpenRouter API (key needed). Pick one in your own `.env` file (git-ignored):

```powershell
Set-Content .env "NOMO_PROVIDER=claude-code"
uv run --locked uvicorn main:app --host 127.0.0.1 --port 8000 --reload
```

| `NOMO_PROVIDER` | Uses | Needs | Model, effort |
| --- | --- | --- | --- |
| `claude-code` | Claude Code CLI (`claude`) | installed and signed in | `sonnet`, `low` |
| `codex` | OpenAI Codex CLI (`codex`) | installed and signed in | `gpt-6-astra`, `low` |
| `copilot` | GitHub Copilot CLI (`copilot`) | installed and signed in | `claude-opus-5.5`, `low` |
| `openrouter` | OpenRouter API, free models only | `OPENROUTER_API_KEY` in `.env` | `recursive/flint-v1.0:free` |
| `mock` | No AI, canned reply | nothing | |

The model and effort defaults are in `config.json`. Override them in `.env` with
`NOMO_<PROVIDER>_MODEL` and `NOMO_<PROVIDER>_EFFORT`, the provider name in capitals with
`_` for `-` (e.g. `NOMO_CLAUDE_CODE_EFFORT=high`, `NOMO_CODEX_MODEL=...`; the allowed
levels depend on the tool). Each one only changes its own provider, so `.env` can hold
settings for several AIs at once. `NOMO_PROVIDER` overrides `provider` in `config.json`. Nomo runs a CLI once per
prompt in an empty temporary folder and uses its output as the answer.

For each provider there is a ready-made `.env.<provider>` file. Use one for a single
run without changing `.env` (keys still come from `.env`):

```powershell
uv run --locked python cli.py --env-file .env.codex "A box 20 x 10 x 5 mm"
uv run --locked uvicorn main:app --reload --env-file .env.codex
```

To add another AI CLI, add an entry under `providers` in `config.json` with
`"type": "cli"` and its `command`, no code change needed. The prompt goes to stdin, or in
place of `{prompt}` if an argument contains it. The model is passed as `--model <model>`,
the effort as `effort-arguments` with `{effort}` in them (e.g. `["--effort", "{effort}"]`).

Keys belong only in `.env`, never in the committed `.env.<provider>` files.

## OpenRouter setup

1. Create an account or sign in at [OpenRouter](https://openrouter.ai).
2. Open [API Keys](https://openrouter.ai/settings/keys), create a key and copy it.
3. From the repository root, create your local `.env` file in PowerShell:

   ```powershell
   Set-Content .env "NOMO_PROVIDER=openrouter`nOPENROUTER_API_KEY=sk-or-v1-..."
   ```

   Use your key in place of `sk-or-v1-...`. The application and CLI load `.env`
   automatically from the same directory as `config.json`. Do not commit or share it.
4. Optionally pick another free model with `NOMO_OPENROUTER_MODEL=...` in `.env`.
5. Start the application:

   ```powershell
   uv run --locked uvicorn main:app --host 127.0.0.1 --port 8000 --reload
   ```

An `OPENROUTER_API_KEY` already set in the terminal takes precedence over the
value in `.env`. Never commit the actual key or include it in issues or
documentation.
