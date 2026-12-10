# microservice-mde-project

Generates Python microservices from a UML model: EVL validation, then a YAML IR, then
FastAPI/SQLAlchemy services run in Docker.

## Requirements

- Eclipse Papyrus 7.1 with Epsilon
- JDK and Apache Ant
- uv (installs Python 3.13 and the generator's dependencies)
- Docker with Compose, for the demo

## Documentation

- `documentation/architecture.md`: generator design and generated code layout
- `documentation/mappings.md`: UML-to-code mappings and EVL constraints (CON-01 to CON-55)
- `documentation/generalized-system-schema.yaml`: YAML IR schema
- `documentation/final_report/final-report.pdf`: final report
- `PAPYRUS_GIT.md`: importing the repo into Papyrus

## Layout

| Path | Contents |
| --- | --- |
| `MicroservicesProfile/` | UML profile, EVL rules, EGL transformations |
| `MicroServiceModels/` | Example models, including `OrderMicroserviceDemo.uml` |
| `generator/` | YAML IR to Python services generator |
| `example/` | Generated demo app |
| `documentation/` | Architecture, mappings, IR schema, final report |
| `tools/` | Makefile helpers and the demo patch |

## Running

Ant runs the whole build: EVL validation, then `output/system.yaml` (only if validation
passes), then the services in `example/`. Point it at your Papyrus plugins folder:

```bash
ant -f build.xml
```
### If this is running on windows:
The default is `~/Applications/papyrus-7.1/Papyrus/plugins`. In PowerShell, quote the
argument: `ant -f build.xml "-Depsilon.plugins=C:\path\to\Papyrus\plugins"`. Override other
paths with `-Dmodel.file=`, `-Doutput.file=` and `-Dcode.dir=` (absolute).

### The demo makefile:

```bash
make demo            # build, run example/ in Docker, call the API, open /docs
make demo-implement  # add one route and call it again
make example-reset   # back to the skeleton
make demo-down       # stop and delete the database
```

## Demo

The build writes `example/` as a skeleton whose routes return 501. `make demo-implement`
applies `tools/demo-implement.patch`, after which customer 1 returns 200, customer 2 returns
404 and orders stay 501. The patch, if you prefer to paste it by hand:

In `example/order-application/order_application/repositories.py`, replace the imports with:

```python
from sqlalchemy import orm

from order_application_generated import repositories, schemas
from order_application_generated.db import models
from order_application_generated.runtime.errors import NotImplementedOperation
```

and `find_customer` in `CustomerRepositoryImpl` with:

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

## EVL validation

`MicroservicesProfile/validation/microservices.evl` implements CON-01 to CON-55
(`documentation/mappings.md`, Section 5). Messages start with the `[CON-xx]` id, then the
element and reason. CON-05 and CON-16 are warnings; the rest are errors.

To run it in Eclipse (needs Epsilon Core and Epsilon EMF Integration from
`https://download.eclipse.org/epsilon/updates/`):

1. Right-click `microservices.evl`, Run As, EVL Validation.
2. On the Models tab add a **UML model** named `Model`, pointing at the `.uml` file to
   validate. Tick "Read on load", untick "Store on disposal".
3. Run. Results show in the Validation view (`constraint` = error, `critique` = warning).
