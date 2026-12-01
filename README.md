# microservice-mde-project

## Generating the Python services

`generator/` turns the system IR into Python packages. The IR format is
`documentation/generalized-system-schema.yaml`; `output/system.yaml`, produced from the
UML model by `ant -f build.xml`, is the source of truth. It needs
[uv](https://docs.astral.sh/uv/).

```bash
cd generator
uv run microservice-generator ../output/system.yaml out
uv run pytest
```

Each application container gets a project directory in the output directory, named
after it in kebab-case, holding two packages named in snake_case. For
`OrderApplication`:

- `out/order-application/order_application_generated/`: abstractions derived from the
  model, with no business logic. Replaced on every run; do not edit.
- `out/order-application/order_application/`: your implementations. Files are created
  only if missing and are never changed afterwards.
- `out/order-application/pyproject.toml`: the project's dependencies and its ruff
  configuration, also created only if missing. Each range starts at the version the
  generator is tested with. Add the dependencies your implementations need.

Output from the earlier flat layout (`out/order_application/` beside
`out/order_application_generated/`) is refused; generate into a new directory and move
your client code into the project directory.

The first run scaffolds stub implementations that answer 501, so the service runs
straight away. Lock its dependencies once, and commit `uv.lock` with your code:

```bash
cd out/order-application
uv lock
```

Each database it depends on needs its URL in `<DATABASE>_URL`, e.g.
`ORDER_DATABASE_URL` for `OrderDatabase`. Serve it from the project directory and open
http://127.0.0.1:8000/docs:

```bash
export ORDER_DATABASE_URL='postgresql+psycopg://<user>:<password>@localhost:5433/orders_db'
uv run uvicorn order_application.main:app
```

Tables are not created at startup. To create them once, with the same environment:

```bash
uv run python -c \
    'from order_application_generated.db import models, session; models.OrderDatabaseBase.metadata.create_all(session.order_database_engine())'
```

Check generated and hand-written code together, with the project's own pinned tools:

```bash
uv run ruff check . && uv run ruff format --check . && uv run ty check . && uv run pytest
```

`tests/test_startup.py` builds the app, so it fails naming any method the model gained
that your code does not implement yet.

Build and run the image from the project directory. The build runs the same checks
first and produces no image if any fails; the container runs as a non-root user and
serves on the modelled container port:

```bash
docker build -f order_application_generated/Dockerfile -t order-application .
docker run --rm -p 127.0.0.1:1000:8080 \
    -e ORDER_DATABASE_URL='postgresql+psycopg://<user>:<password>@<host>:5432/orders_db' \
    order-application
```

If you remove a dependency the generated code needs from `pyproject.toml`, the next run
of the generator fails naming it and writes nothing.

Implement a route by editing its method in
`out/order-application/order_application/routers.py`. Rerunning
the generator keeps your edits; if the model gains a method, startup fails naming it until
you implement it. The PostgreSQL tests need Docker; they start a throwaway
`postgres:17-alpine` container.

Nothing is written if the IR is invalid; the error names the offending IR location and,
where relevant, its CON-xx rule. The design is in `docs/python-generator/architecture.md`,
acceptance criteria in `docs/python-generator/generator.feature`, and decisions in
`docs/python-generator/decisions.md`.

## Running the EVL validation

The canonical rules in `validation/microservices.evl` implement CON-01 through
CON-55 in Section 5 of `documentation/mappings.md`. Each message starts with its
`CON-xx` id. CON-05 and CON-16 are warnings; all other rules report errors.

Prerequisites: Eclipse with Papyrus and Epsilon installed (Help, Install New Software,
`https://download.eclipse.org/epsilon/updates/`, pick "Epsilon Core" and "Epsilon EMF
Integration"). Import the profile project and the project containing your application model.

1. Open `validation/microservices.evl` and choose Run As, EVL Validation.
2. On the Models tab add a model of type **UML model**:
   - Name: `Model`
   - Model file: the `.uml` application model to validate, with `MicroservicesProfile` applied
   - Tick "Read on load", untick "Store on disposal".
3. Run. Failures appear in the Validation view; `constraint` rows are errors, `critique`
   rows are warnings.

Save the launch configuration as `validation/microservices.launch` (Common tab, Shared file)
so the team gets the same settings.

The validator follows method dependencies through service and utility branches,
checks router scopes independently through class dependencies, and terminates on
cycles. Inherited container roles are recognized. Profile definitions, stereotype
extensions and canonical UML libraries are excluded from application validation.
Standard primitive types are checked by library identity, not just by name.

## Running the validation tests without Eclipse

With Python 3, a JDK, and Papyrus/Epsilon jars installed locally, run:

```bash
python3 validation/run_tests.py --plugins /path/to/Papyrus/plugins
```

Alternatively set `EPSILON_PLUGINS`. The runner also recognizes
`~/Applications/papyrus-7.1/Papyrus/plugins` by default. It compiles the test harness
into a temporary directory and runs the actual EVL engine. It does not download
dependencies or load or modify any repository application model.

The tests create isolated in-memory models from the shared profile and standard
primitive library. They cover valid direct and service-mediated calls, utility
cycles, association-owned and class-owned ends, optional and collection returns,
all 55 constraint failures, and malformed or unresolved model elements.

## Validation policies

CON-45 currently compares quoted, case-preserving PostgreSQL identifiers after
the standard 63-byte UTF-8 identifier limit, including multibyte truncation
collisions. The generator must use the same policy, or this comparison must be
updated when the identifier-generation decision in mappings.md is settled.

Python names use NFKC normalization and the Java runtime's Unicode identifier
tables, with Python reserved keywords excluded. Non-ASCII naming requires a Java
runtime whose Unicode repertoire covers the target Python identifiers.

These checks validate the declared model. Argument binding, handwritten method
behavior, API serialization, and SQL/YAML/code generation remain separate work.
