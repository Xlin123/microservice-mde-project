# Python generator architecture

The generator follows the Generation Gap pattern. Everything derived from the model
is regenerated on every run and contains no business logic. Everything hand-written
lives in a separate package that the generator creates once and never overwrites.

```mermaid
flowchart LR
    IR[("system IR<br/>YAML")] --> Loader["loader + rules<br/>(validated IR)"]
    subgraph generator["microservice_generator"]
        Loader --> Render["render<br/>(Jinja2)"]
        Base["base/<br/>templates + runtime"] --> Render
    end
    Render -->|every run| Gen["&lt;service&gt;_generated/<br/>abstract classes, no logic"]
    Render -->|only missing files| Client["&lt;service&gt;/<br/>hand-written implementations"]
    Client -->|imports, subclasses| Gen
```

## Packages

| Package | Location | Written | Contains |
|---|---|---|---|
| base | `generator/src/microservice_generator/base/` | by us, in the generator | `templates/`: Jinja2 templates, one per generated file. `runtime/`: plain Python copied verbatim into every generated package. |
| generated | `out/<project>/<service>_generated/` | every run, replaced whole | Abstract routers, services and repositories; Pydantic schemas; SQLAlchemy models; engine factories; `create_app()`; the Dockerfile and its build-context allowlist. No business logic. |
| client | `out/<project>/<service>/` | first run only, per file | Concrete subclasses of the generated abstracts and `main.py`. Owned by the user. |
| project | `out/<project>/pyproject.toml`, `out/<project>/tests/test_startup.py` | first run only | Runtime and dev dependency ranges, the ruff and pytest configuration, and a startup test. Owned by the user. |

`<service>` is the application's package name, e.g. `order_service`, and `<project>`
the same name in kebab-case, e.g. `order-service`. Each application is one project
directory holding both packages.

## Generator layout

```text
generator/src/microservice_generator/
  base/
    templates/
      generated/              rendered into <service>_generated/
        __init__.py.j2
        app.py.j2
        schemas.py.j2
        routers.py.j2
        services.py.j2
        repositories.py.j2
        db/models.py.j2
        db/session.py.j2
        Dockerfile.j2
        Dockerfile.dockerignore.j2
      project/                rendered into <project>/ only if the file is missing
        pyproject.toml.j2
        test_startup.py.j2        rendered into <project>/tests/
      client/                 rendered into <service>/ only if the file is missing
        __init__.py.j2
        main.py.j2
        routers.py.j2
        services.py.j2
        repositories.py.j2
    runtime/                  copied verbatim into <service>_generated/runtime/
      __init__.py
      errors.py
  yaml_source.py  loader.py  rules.py  syntax.py  ir.py   input: unchanged
  naming.py                   Python and SQL names, collision checks
  views.py                    IR -> plain view objects the templates read
  render.py                   Jinja2 environment and rendering
  layout.py                   template path -> output path
  manifest.py                 names a pyproject.toml lacks, compared with the template's
  writer.py                   writes generated/ atomically, client/ if missing
  cli.py
```

Templates hold every line of generated code. Python code decides *what* to render
(`views.py`, `layout.py`) and never builds source text itself.

The Jinja2 environment uses `StrictUndefined` (a missing variable is an error),
`autoescape=False` (the output is Python, not HTML), and a `pyrepr` filter. Every
model string placed in a literal goes through `pyrepr`, so it cannot break out.

## Generated package

Each abstract class declares its model dependencies (`depends_on`) as constructor
parameters typed by the other abstracts, and each modelled method as an
`abc.abstractmethod` with the modelled signature.

```python
# order_service_generated/services.py
class OrderService(abc.ABC):
    def __init__(self, *, order_repository: repositories.OrderRepository) -> None:
        self.order_repository = order_repository

    @abc.abstractmethod
    def create_order(self, *, customer_id: int) -> schemas.OrderSchema: ...
```

Routers are abstract too. How a route's inputs map onto the service calls it makes
is not modelled (mappings.md 5.10 leaves argument binding to the implementation),
so a generated handler would have to guess. `routers.py` declares one abstract
method per route, and `build_router()` registers each one with FastAPI under the
modelled method, path, parameter kinds and response.

```python
# order_service_generated/routers.py
class OrdersRouter(abc.ABC):
    def __init__(self, *, order_service: services.OrderService) -> None:
        self.order_service = order_service

    @abc.abstractmethod
    def get_order(self, *, order_id: int) -> schemas.OrderSchema: ...


def build_orders_router(implementation: OrdersRouter) -> fastapi.APIRouter:
    router = fastapi.APIRouter(prefix='/orders', tags=['OrdersRouter'])
    router.add_api_route('/{order_id}', implementation.get_order, methods=['GET'])
    ...
```

`app.py` exposes the only entry point:

```python
def create_app(*, orders_router: routers.OrdersRouter) -> fastapi.FastAPI: ...
```

It takes one implementation per router, includes the routers in registration order,
and installs the runtime handler that turns `NotImplementedError` into a 501 naming
the operation.

## Client package

On the first run the generator writes stubs: one subclass per abstract, each method
raising `NotImplementedError`, and a `main.py` that wires them together.

```python
# order_service/main.py (hand-written after the first run)
from order_service_generated.app import create_app
from order_service_generated.db import session

from order_service.repositories import OrderRepositoryImpl
from order_service.routers import OrdersRouterImpl
from order_service.services import OrderServiceImpl

orders_db_engine = session.orders_db_engine()
order_repository = OrderRepositoryImpl(orders_db_engine=orders_db_engine)
app = create_app(
    orders_router=OrdersRouterImpl(order_service=OrderServiceImpl(order_repository=order_repository)),
)
```

Serve with `uvicorn order_service.main:app` from `out/order-service/`. Without
`ORDERS_DB_URL`, the import fails
before the server accepts requests.

When the model changes, the generated abstracts change too. A client class that no
longer implements an abstract method fails at instantiation, at startup, with
Python's standard `TypeError` naming the missing method. Nothing is silently out of date.

## Writing

- `<service>_generated/` is staged in a sibling temporary directory and swapped in
  with `rename`, replacing the previous generated package whole. Stale files from a
  previous model cannot survive.
- Each client file is created with `open(path, 'x')`: it is written if missing and left
  untouched if present. The generator never edits or deletes client files. It reads one:
  an existing `pyproject.toml`, opened without following symbolic links and capped at
  1 MiB, and refuses to write anything if the file no longer lists a dependency the
  generated code needs.
- The output directory may already exist and contain anything; the generator only
  touches `<project>/<service>_generated/` and missing files under
  `<project>/<service>/`. A symbolically linked project directory is refused, and so is
  output from the earlier flat layout, which kept both packages directly in the output
  directory.

## Image

`<service>_generated/Dockerfile` builds the project from its own directory, after
`uv lock`:

```bash
docker build -f order_service_generated/Dockerfile -t order-service .
```

```mermaid
flowchart LR
    Uv["uv<br/>(pinned image)"] --> Check
    Uv --> Build
    Check["check<br/>uv sync --locked<br/>ruff, ty, pytest"] -->|/checked marker| Runtime
    Build["build<br/>uv sync --locked --no-dev"] -->|/opt/venv| Runtime["runtime<br/>non-root, uvicorn on containerPort"]
```

The runtime stage copies a marker from the check stage. BuildKit skips stages nothing
depends on, so without the marker an image could be built without the checks. Every
base image is pinned by digest. `Dockerfile.dockerignore`, beside the Dockerfile, is an
allowlist: only `pyproject.toml`, `uv.lock`, both packages and `tests/` enter the build
context.

