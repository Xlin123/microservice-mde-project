# Generated service packaging: implementation plan

Goal: each generated application is a self-contained project that declares its
dependencies, passes static checks, and builds into a container image only if those
checks pass. This covers the Python half of #16 (Dockerfiles and dependency manifests).

## Current state

- Output is flat: every application writes `out/<package>/` (client, scaffolded once) and
  `out/<package>_generated/` (replaced every run) side by side (`layout.py`, `writer.py`).
- Generated services declare no dependencies. Generated code imports `fastapi`,
  `pydantic` and `sqlalchemy` unconditionally (`db/` is always generated); a database URL
  needs a driver, `psycopg`; serving needs `uvicorn`. The README fetches them unpinned
  with `uv run --no-project --with ...` (`README.md:42`).
- The generator tests against versions locked in `generator/uv.lock`: fastapi 0.165.0,
  pydantic 2.14.4, sqlalchemy 2.1.9, psycopg 3.3.9. uvicorn is not locked anywhere.
- Generated code passes `ruff check` and `ruff format --check` (enforced by a generator
  test). Client code is never checked. Nothing is type-checked.
- Nothing generates Dockerfiles yet. Each application is a container in the model
  (MAP-01) with a `containerPort`.
- ty 1.0.0 on a service generated from `output/system.yaml` reports one error:
  `runtime/errors.py` registers a handler whose `error` parameter is typed
  `NotImplementedOperation`, which Starlette's `ExceptionHandler` type does not accept.
  Everything else passes.

## Gates before an image exists

Ordered cheapest first; each stops the pipeline.

| # | Gate | Catches | Where it runs |
|---|---|---|---|
| 1 | EVL (`ant validate`) | Model errors, including UML-only rules (CON-06, 20, 33, 42, 46) | Build, exists |
| 2 | Generate | IR errors; nothing is written on failure | Generator, exists |
| 3 | Manifest drift | Client `pyproject.toml` lacks a dependency generated code needs | Generator, milestone 3 |
| 4 | `uv sync --locked` | `uv.lock` out of date with `pyproject.toml` | Dockerfile `check` stage |
| 5 | `ruff check`, `ruff format --check` | Lint, format, and ruff's `S` (bandit) security rules, on generated and client code | Dockerfile `check` stage |
| 6 | `ty check` | Implementations with the wrong types, misspelt attributes, wrong engines | Dockerfile `check` stage |
| 7 | `pytest` | A scaffolded `tests/test_startup.py` builds the app, so a client missing a modelled method fails here; plus the client's own tests | Dockerfile `check` stage |
| 8 | `docker build` runtime stage | `uv sync --locked --no-dev`, non-root user, `uvicorn` on the modelled `containerPort` | Dockerfile runtime stage |

Not included: a dependency vulnerability audit (decided against), a Dockerfile linter
and an image scanner (#17 or #18 if wanted), bandit (ruff's `S` rules cover it),
secret scanning (generated code holds no credentials, decision 30).

## Decisions

All decided 2026-12-01. Each is numbered in
`docs/python-generator/decisions.md` when a milestone builds it.

| # | Question | Outcome |
|---|---|---|
| P1 | Where does `pyproject.toml` go? | One project per application: `out/<project>/` holds `pyproject.toml`, `<package>/` and `<package>_generated/`. One application = one project = one image. |
| P2 | Project directory name? | The hyphenated distribution name, `out/order-application/`. It cannot collide with the `order_application` package and is the `[project] name`. |
| P3 | Who owns `pyproject.toml`? | The client: scaffolded once, never overwritten. Every run checks it still lists each dependency generated code needs and fails naming the missing ones. |
| P4 | How are versions pinned? | Ranges plus a committed `uv.lock`. Lower bound = the version the generator tests against; upper bound = the next release that may break: next minor for 0.x, SQLAlchemy and ty (fastapi `<0.166`, sqlalchemy `<2.2`, ty `<1.1`), next major otherwise (pydantic `<3`, psycopg `<4`). The generator never runs `uv` or touches the network. |
| P5 | Add `uvicorn` to the generator's dev group? | Yes, approved. Plain `uvicorn`, not `uvicorn[standard]`. |
| P6 | Where do the pre-image gates run? | In a Dockerfile `check` stage. The runtime stage copies a marker file from it, so BuildKit cannot skip the stage and an image cannot exist unless the gates pass. |
| P7 | Type checker? | ty (`>=1.0.0,<1.1`), approved, in the generated project's dev group and the generator's, so a generator test proves generated code passes it. Same vendor as ruff and uv; built-in Pydantic support, so no plugin. Its versioning policy allows new errors only in minor releases. Risk: 1.0.0 was released 2026-12-01. |
| P8 | Dependency vulnerability audit? | No. |
| P9 | Who owns the Dockerfile? | Generated, at `<package>_generated/Dockerfile` with `Dockerfile.dockerignore` beside it, built with `docker build -f <package>_generated/Dockerfile .`; replaced every run, so port or package changes in the model always reach it. Everything in it derives from the model and it holds no business logic, which is the generated layer's definition. Rejected: a client-owned Dockerfile (model changes never reach it) and a generated one at the project root (the writer would need to replace single marked files). |

Not a decision: fastapi, pydantic, sqlalchemy, `psycopg[binary]` and uvicorn are always
runtime dependencies; ruff, ty and pytest are the dev group. `requires-python = ">=3.13"`.
`[tool.uv] package = false`, since the service is run, not installed. The scaffolded
`pyproject.toml` carries the generator's ruff configuration plus the `S` rules.

## Version sources

- **Python dependencies.** Ranges live literally in
  `base/templates/project/pyproject.toml.j2`. A test parses `generator/uv.lock` with
  `tomllib` and asserts each lower bound equals the locked version and the locked
  version is below the upper bound.
- **Base images.** `python:3.13-slim` and `ghcr.io/astral-sh/uv:<version>` are pinned by
  digest in the Dockerfile template. No lockfile covers them, so bumping is manual; a
  test asserts every `FROM` carries a digest.

## Milestones

All five are built: #33 (1), #34 (2), and the PR holding 3 to 5. Decisions 39 to 47 in
`docs/python-generator/decisions.md` record them.

Each ends with `uv run pytest`, `ruff check`, `ruff format --check` and a check-in, and
records the decisions it builds.

1. **Project layout (P1, P2).** `plan()` nests both packages under the project directory;
   `writer.py` replaces `<project>/<package>_generated/` and creates missing client files
   there. If `out/<package>/main.py` exists at the old flat location, fail and name it.
   Update tests that build paths, `test_system_yaml.py`, the README and the `main.py`
   docstring.
2. **Manifest and static checks (P3, P4, P5, P7).** Render `pyproject.toml` as a client
   file. Add uvicorn and ty to the generator's dev group. Fix the handler type in
   `runtime/errors.py`. New tests: the file parses and lists exactly the expected
   distributions; ranges start at, and admit, the `generator/uv.lock` versions; generated
   and client code pass `ty check`.
3. **Drift check (P3).** On regeneration, read the existing client `pyproject.toml` with
   `tomllib` and fail, naming each required distribution it no longer lists. Name
   comparison only: version specifiers would need `packaging`, and the lock enforces
   versions. New tests: a removed dependency fails naming it; an extra dependency is
   kept; a malformed file fails with its path.
4. **Startup test and Dockerfile (P6, P9).** Scaffold `tests/test_startup.py`. Render the
   Dockerfile with `check` and runtime stages. New tests: every `FROM` is digest-pinned;
   the exposed and served port is the modelled `containerPort`; the runtime stage depends
   on the `check` stage.
5. **End to end.** Generate `output/system.yaml`, `uv lock`, `docker build`, run the
   container, request `/openapi.json`. A second case breaks a client method's return
   type and asserts the build fails at `ty check`. Needs Docker and the network, like
   the PostgreSQL tests. Update the README and `generator.feature`.

## Risks and unknowns

- **Breaking layout change.** Existing `out/` directories need regenerating into a fresh
  directory, with client code moved by hand. Milestone 1's guard makes this loud.
- **ty is new at 1.0.** A false positive in 1.0.x would block builds; the range admits
  1.0.x bug fixes. Fallback: mypy with the pydantic plugin.
- **Verified:** `uv run uvicorn <package>.main:app` from the project directory finds the
  packages without `--app-dir` (milestone 2), and BuildKit honours
  `Dockerfile.dockerignore` beside a Dockerfile in a subdirectory (milestone 4: `.env`,
  `.venv/` and stray files stayed out of the check stage).
- **Out of scope:** Compose files (#17), the orchestrator (#18), and bumping versions or
  digests automatically.
