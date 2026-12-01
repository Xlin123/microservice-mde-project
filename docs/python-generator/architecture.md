# Python generator architecture

Generation gap: model-derived code is regenerated every run and holds no logic;
hand-written code lives in a package the generator creates once.

```mermaid
flowchart LR
    IR[("system IR")] --> Loader["loader + rules"]
    Loader --> Render["render (Jinja2)"]
    Base["base/ templates + runtime"] --> Render
    Render -->|every run| Gen["&lt;pkg&gt;_generated/"]
    Render -->|missing files only| Client["&lt;pkg&gt;/ and project files"]
    Client -->|subclasses| Gen
```

## Output

```text
out/compose.yaml                  every run: databases, migrate and app services
out/secrets/<database>-password   yours; Docker secrets
out/<project>/                    kebab-case, e.g. order-service
  pyproject.toml                  once
  tests/test_startup.py           once
  <pkg>/                          once per file: implementations, main.py
  <pkg>_generated/                every run: abstracts, schemas, models, create_app(),
                                  runtime/, Dockerfile, Dockerfile.dockerignore
```

## Generator

```text
generator/src/microservice_generator/
  base/templates/{generated,client,project}/   one template per output file
  base/runtime/                 copied into <pkg>_generated/runtime/
  yaml_source, loader, rules, syntax, qualified, ir   parse and validate the IR
  naming.py                     names and collision checks
  views.py                      IR -> view objects the templates read
  render.py                     Jinja2: StrictUndefined, no autoescape, pyrepr filter
  compose.py                    IR -> Compose services, names and volumes checked
  layout.py                     what to write where
  manifest.py                   dependencies a pyproject.toml lacks
  writer.py                     atomic generated/, create-only client files
```

Every model string placed in a literal goes through `pyrepr`.

## Runtime shape

- Abstracts take their `depends_on` through keyword-only constructors and declare
  each modelled method as an `abc.abstractmethod`.
- `build_<router>()` registers generated wrappers with the modelled signatures, each
  forwarding to the implementation.
- `create_app(**routers)` includes the routers and maps `NotImplementedOperation`
  to 501.
- `db/session.py` builds engines from `runtime/database.py`, which reads
  `<DATABASE>_URL` and, if set, `<DATABASE>_PASSWORD_FILE`.
- A client class missing an abstract method fails at startup with a `TypeError`
  naming it; `tests/test_startup.py` catches this first.

## Writing

- `<pkg>_generated/` is staged beside its target and swapped in with `rename`.
- Client and project files are created with `open(path, 'x')`, never edited.
- The only client file read is `pyproject.toml` (no-follow, 1 MiB cap), to check its
  dependencies.

## Image

```mermaid
flowchart LR
    Check["check: uv sync --locked, ruff, ty, pytest"] -->|/checked| Runtime
    Build["build: uv sync --locked --no-dev"] -->|/opt/venv| Runtime["runtime: uid 10001, uvicorn"]
```

`runtime` copies `/checked`, so BuildKit cannot skip `check`.
