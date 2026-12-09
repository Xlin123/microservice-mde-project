# microservice-mde-project

## Running everything

Needs Papyrus 7.1 (with Epsilon), a JDK, Ant, uv and Docker. `make help` lists the targets.

```bash
make generate    # Ant build: EVL validation -> output/system.yaml -> example/
make demo        # build, run example/ in Docker, call its API, open /docs
make example-reset   # back to the skeleton after pasting in the route below
make demo-down   # stop it and delete the database
```

`ant -f build.xml` alone does the build: it validates the model with EVL, writes
`output/system.yaml` only if validation passes, then generates the services into `example/`.
Override with `-Dmodel.file=`, `-Doutput.file=` and `-Dcode.dir=` (absolute paths).

## Demo

`example/` holds no application code: the build writes it as a skeleton whose routes answer
501. `make demo` shows that; `make demo-implement` then adds one route by applying
`tools/demo-implement.patch`, rebuilds the app and calls it again. Both detect the stage from
`routers.py` and check the matching status codes (customer 1 is 200, customer 2 is 404, orders
stay 501). `make example-reset` returns to the skeleton.

The patch makes these edits, which you can also paste in by hand.
In `example/order-application/order_application/repositories.py`, replace the imports with:

```python
from sqlalchemy import orm

from order_application_generated import repositories, schemas
from order_application_generated.db import models
from order_application_generated.runtime.errors import NotImplementedOperation
```

and replace `find_customer` in `CustomerRepositoryImpl` with:

```python
    def find_customer(self, *, customer_id: int) -> schemas.CustomerSchema | None:
        with orm.Session(self.order_database_engine) as session:
            customer = session.get(models.Customer, customer_id)
            return None if customer is None else schemas.CustomerSchema.model_validate(customer)
```

In `example/order-application/order_application/routers.py`, replace `get_customer` in
`CustomerRouterImpl` with:

```python
    def get_customer(self, *, customer_id: int) -> schemas.CustomerSchema | None:
        return self.customer_repository.find_customer(customer_id=customer_id)
```

Design: `documentation/architecture.md`.

## Running the EVL validation

The rules in `MicroservicesProfile/validation/microservices.evl` (the file `build.xml` runs) implement CON-01 through
CON-55 in Section 5 of `documentation/mappings.md`. Each message starts with its
`[CON-xx]` id, followed by the affected element and a reason on separate lines.
The console also reports the total errors and warnings. CON-05 and CON-16 are warnings; all other rules report errors.

Prerequisites: Eclipse with Papyrus and Epsilon installed (Help, Install New Software,
`https://download.eclipse.org/epsilon/updates/`, pick "Epsilon Core" and "Epsilon EMF
Integration"). Import the profile project and the project containing your application model.

1. Open `MicroservicesProfile/validation/microservices.evl` and choose Run As, EVL Validation.
2. On the Models tab add a model of type **UML model**:
   - Name: `Model`
   - Model file: the `.uml` application model to validate, with `MicroservicesProfile` applied
   - Tick "Read on load", untick "Store on disposal".
3. Run. Failures appear in the Validation view; `constraint` rows are errors, `critique`
   rows are warnings.

Save the launch configuration as `MicroservicesProfile/validation/microservices.launch` (Common tab, Shared file)
so the team gets the same settings.

The validator follows method dependencies through service and utility branches,
checks router scopes independently through class dependencies, and terminates on
cycles. Inherited container roles are recognized. Profile definitions, stereotype
extensions and canonical UML libraries are excluded from application validation.
Standard primitive types are checked by library identity, not just by name.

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
