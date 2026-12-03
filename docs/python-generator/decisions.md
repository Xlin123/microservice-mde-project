# Python generator decisions

| # | Decision | Why |
|---|---|---|
| 1 | Input is the IR in `documentation/generalized-system-schema.yaml` (version `"1.0"`). `output/system.yaml`, built from the UML model, is the source of truth; a test generates, lints, serves and migrates it. | Work against what the transformation produces. |
| 2 | uv project in `generator/`, Python 3.13. Superseded in part by 19. | |
| 3 | YAML via a `SafeLoader` that rejects aliases and duplicate keys; input capped at 1 MiB. | Aliases expand exponentially; PyYAML keeps the last duplicate silently. |
| 4 | Unknown IR keys are errors. | A typo would drop part of the model. |
| 5 | Multiplicities are quoted strings. | Unquoted `1` is an integer. |
| 6 | Rules the generator relies on are rechecked on the IR, citing CON-xx. | The IR can be hand-edited or mis-transformed. |
| 7 | Names: ASCII Python identifiers, no dunders; URL segments `[A-Za-z0-9._~-]`. | Every name reaches source or disk. |
| 8 | One package per application container. Naming superseded by 34. | Container names are free text. |
| 9 | Database containers get no package; their entities are generated into each dependent application. | A database is not Python code. |
| 10 | Superseded by 18. | |
| 11 | The output directory is created `0700`. | Least privilege. |
| 12 | `redirect_slashes=False`. | Served URL = prefix + path exactly (CON-39). |
| 13 | Routes register fixed segments before placeholders. | `/{id}` would capture `/latest`. |
| 14 | Placeholders are path parameters, other primitives query parameters, entities the JSON body. Optional inputs default to `None`. | Entities don't fit in a URL. |
| 15 | One Pydantic schema per entity for requests and responses: scalar and foreign-key columns, no nesting. | Keys are app-supplied (37), so shapes match. |
| 16 | A route without a return answers 204. | |
| 17 | Handlers are keyword-only snake_case functions. Collisions, keywords and shadowed module globals or `BaseModel` attributes are errors. | Collisions must fail, not merge. |
| 18 | Generation gap: `base/` (templates, runtime), `<pkg>_generated/` (no logic; staged and swapped in with `rename` every run), `<pkg>/` (scaffolded once). Layout superseded by 39. | Regeneration never destroys hand-written code. |
| 19 | Code is rendered from Jinja2 templates; Python builds view objects, never source text. | Templates show the output as it looks. |
| 20 | Shared runtime code lives in `base/runtime/` and is copied verbatim. | Real, linted, testable code. |
| 21 | `create_app(**routers)` is generated; the client `main.py` builds implementations and calls it. | Wiring stays generated. |
| 22 | Routers are abstract classes. | Input-to-service binding isn't modelled. |
| 23 | Stubs raise `NotImplementedOperation` → 501 naming the operation. Other `NotImplementedError`s stay 500 without detail. | No fake success; no leaked library messages. |
| 24 | `build_<router>()` registers generated wrappers with the modelled signatures, never the implementation's methods, and rejects non-router objects. | An implementation can't change the HTTP interface. |
| 25 | `main.py` builds repositories, then services in dependency order, then routers. Service cycles are errors. | Constructor injection can't build a cycle. |
| 26 | Generated and client code pass ruff check and format. Model names shadowing generated names are errors. | Shadowing breaks imports or calls. |
| 27 | One declarative base per database. | `create_all` must stay within one database. |
| 28 | Primary keys use `autoincrement=False`. | See 37. |
| 29 | Table and column names are the model names, quoted as needed; over 63 bytes is an error. | PostgreSQL truncates silently (CON-45). |
| 30 | Each database URL comes only from `<DATABASE>_URL`. If `<DATABASE>_PASSWORD_FILE` is set (a Docker secret), the password is read from it and the URL must not carry one. Errors name variables and paths, never URLs or passwords. Logic in `runtime/database.py`. | Several databases; no credentials in code, env or errors. |
| 31 | Repositories receive one `Engine` per database they use; `main.py` creates engines at import. `main.py`'s lifespan creates missing tables when the server starts, not on import. | Injected dependencies; misconfiguration fails before serving. One replica, so no race creating tables; imports and the image's checks need no database. |
| 32 | Relationships name `foreign_keys`; self-references set `remote_side`. Column, key and relationship names must be distinct. | Disambiguates multiple associations. |
| 33 | Elements have canonical qualified names (`<container>.<class>.<method>`, `.` and `\\` escaped). References are parsed and re-joined; redundant `container` and `role` fields must match their keys. | Catches drift between keys and fields. |
| 34 | Container names become snake_case packages (`OrderApplication` → `order_application`), and `<DATABASE>_URL` names follow. | Lower-casing alone gives `orderapplication`. |
| 35 | Templates wrap long `def`s and calls: one line within 110 characters, else one entry per line with a trailing comma. | ruff format keeps both. |
| 36 | A `0..1` route result of `None` answers 404 (`errors.found_or_404`); the route declares the type without `None`. | REST lookups; use `0..*` for an empty 200. |
| 37 | The application supplies primary-key values. | Keeps 15's single schema valid. |
| 38 | No parameter defaults: the EVL rejects them (CON-53). | The IR has nowhere to carry them. |
| 39 | Each application is a project directory in kebab-case (`order-application/`), starting and ending with a letter or digit, holding both packages. | One application = one project = one image. |
| 40 | The writer refuses flat-layout leftovers and a symlinked project directory before writing anything, and never follows a symlinked client path. | Two copies of client code; writes outside the output. |
| 41 | Each project gets a `pyproject.toml`, scaffolded once: fastapi, pydantic, sqlalchemy, `psycopg[binary]`, uvicorn; dev pytest, ruff, ty. | Declared dependencies, editable by the user. |
| 42 | Ranges run from the version in `generator/uv.lock` to the next possibly breaking release. The user commits `uv.lock`. | Tested versions; the lock pins the rest. |
| 43 | Code is checked with the project's ruff config (plus `S` rules) and ty. `<pkg>_generated` imports form their own isort section. | One import order valid under both configs. |
| 44 | Removed: the generator no longer checks an existing `pyproject.toml`. | Not needed for this project. |
| 45 | Removed: no scaffolded startup test. A missing method still fails at uvicorn startup (31). | Not needed without a check stage. |
| 46 | `<pkg>_generated/Dockerfile`: `build` (`uv sync --locked --no-dev`) then `runtime` (no uv, uid 10001, modelled port). Base images by tag: `ghcr.io/astral-sh/uv:0.13.8`, `python:3.13-slim`. Checks run outside the image. | Simple, reproducible from `uv.lock`. |
| 47 | `Dockerfile.dockerignore` is an allowlist. | Secrets and caches stay out of the context. |
| 48 | `out/compose.yaml` is generated and replaced every run, only over a file starting with the generator's marker, never through a symlink. Model strings are JSON-quoted. Overrides go in `compose.override.yaml`. | Always matches the model; can't clobber or be injected. |
| 49 | One default network. Services are named in kebab-case; an application reaches only its own databases. Host ports bind to `127.0.0.1`. | The model has no app→app dependency (REL-09). |
| 50 | Database passwords are Docker secrets from `out/secrets/<database>-password`. PostgreSQL reads `POSTGRES_PASSWORD_FILE`; applications get a password-less URL and `<DATABASE>_PASSWORD_FILE` (30). The database user is `app`. | No credentials in the file, env or code. |
| 51 | Superseded by 31: tables are created when the server starts. | |
| 52 | Databases have a `pg_isready` healthcheck and applications one on `/openapi.json`; PostgreSQL is `postgres:17-alpine`. | `docker compose up --wait` returns only once services answer. |
| 53 | `volume` is a Docker named volume, validated as one. Compose service names and volumes must be unique. | Invalid or shared volumes would fail or corrupt data. |
| 54 | `example/` is the generated output of `output/system.yaml` with one route implemented by hand; a test runs ruff and ty on it. | A runnable walkthrough that still compiles. |
| 55 | `example/` commits only `pyproject.toml`, `uv.lock` and its README. `compose.yaml`, `order_application_generated/` and the stub `order_application/` are gitignored and written by `make generate`; targets that need them depend on it. The hand-written route from 54 moves to `example/README.md` for pasting in during the demo; `make example-reset` restores the stubs. | Generated code can't drift from the generator; the demo starts from the real skeleton. |
