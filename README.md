# microservice-mde-project

## Running everything

Needs Papyrus 7.1 (with Epsilon), a JDK, Ant, uv and Docker. `make help` lists the targets.

```bash
make all         # model check, model -> IR, negative case, generate, generator tests, lint
make test-validation   # the 110-case EVL rule test suite (~4 min), not part of all
make demo        # generate example/ as a skeleton, run it in Docker, call its API, open /docs
make example-reset   # back to the skeleton after pasting the route from example/README.md
make demo-down
```

If Papyrus is elsewhere, pass `PAPYRUS_PLUGINS=/path/to/Papyrus/plugins`. Each step prints one
line; full output is in `.build/logs/`, and a failing step prints its log. `VERBOSE=1` streams
everything.

## Checking a saved model

Before validating or transforming a model, check that Papyrus saved its profile data intact:

```bash
python3 tools/model-check/check_model.py MicroServiceModels/MicroServiceModels.uml
```

This needs only the EMF and UML2 jars bundled with Papyrus, not Epsilon. See
`docs/model-serialization/serialization.md` for which files must be loaded together and how
to hand a model to the transformation pipeline.

## Generating the Python services

Needs [uv](https://docs.astral.sh/uv/). Input is `output/system.yaml` (from `ant -f build.xml`).

```bash
cd generator
uv run microservice-generator ../output/system.yaml out
uv run pytest
```

Each application becomes `out/<project>/`, e.g. `out/order-application/`:

- `order_application_generated/`: replaced every run; don't edit.
- `order_application/`, `pyproject.toml`: created once; yours.

From the project directory:

```bash
uv lock                       # once; commit uv.lock
export ORDER_DATABASE_URL='postgresql+psycopg://<user>:<password>@localhost:5433/orders_db'
# or: a URL without the password, plus ORDER_DATABASE_PASSWORD_FILE=<path to the password>
uv run uvicorn order_application.main:app
uv run ruff check . && uv run ruff format --check . && uv run ty check .
docker build -f order_application_generated/Dockerfile -t order-application .
```

Stubs answer 501 until you implement them in `order_application/routers.py`. The server
creates missing tables when it starts.

Run the whole system with Docker Compose, from `out/`, after `uv lock` in each project:

```bash
mkdir -p secrets && (umask 077; openssl rand -hex 16 > secrets/order-database-password)
docker compose up --build --wait   # returns once each app is serving, so it reached its databases
docker compose exec order-database psql -U app -d orders_db -c '\dt'   # the tables the app created
```

A worked example with every step, from model to a database round trip: `example/`.

Design: `docs/python-generator/`.

## Running the EVL validation

The canonical rules in `validation/microservices.evl` implement CON-01 through
CON-55 in Section 5 of `documentation/mappings.md`. Each message starts with its
`[CON-xx]` id, followed by the affected element and a reason on separate lines.
The console also reports the total errors and warnings. CON-05 and CON-16 are warnings; all other rules report errors.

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
