# Example: OrderApplication end to end

Generated from `output/system.yaml` (the `OrderMicroserviceDemo` model), with one route
implemented by hand: `GET /customers/{customer_id}`. Everything else is as generated.

Only the client-owned files are committed. Generate the rest, then run it, from the
repository root:

```bash
make generate    # writes compose.yaml and order_application_generated/; keeps the files below
make demo        # generates, starts it in Docker, calls the API, opens /docs
```

Hand-written changes, the only ones in this directory:

- `order_application/repositories.py`: `CustomerRepositoryImpl.find_customer` reads
  the customer with SQLAlchemy.
- `order_application/routers.py`: `CustomerRouterImpl.get_customer` calls it.

## 1. Model to IR

From the repository root; validates with the EVL, then writes `output/system.yaml`:

```bash
ant -f build.xml
```

## 2. Generate

```bash
cd generator
uv run microservice-generator ../output/system.yaml /tmp/mde-e2e
cd /tmp/mde-e2e
(cd order-application && uv lock)
mkdir -p secrets && (umask 077; openssl rand -hex 16 > secrets/order-database-password)
```

To run this example instead, use `make demo` from the repository root.

## 3. Implement a route

In `order-application/order_application/repositories.py`:

```python
from sqlalchemy import orm

from order_application_generated import repositories, schemas
from order_application_generated.db import models
from order_application_generated.runtime.errors import NotImplementedOperation
```

```python
    def find_customer(self, *, customer_id: int) -> schemas.CustomerSchema | None:
        with orm.Session(self.order_database_engine) as session:
            customer = session.get(models.Customer, customer_id)
            return None if customer is None else schemas.CustomerSchema.model_validate(customer)
```

In `order-application/order_application/routers.py`:

```python
    def get_customer(self, *, customer_id: int) -> schemas.CustomerSchema | None:
        return self.customer_repository.find_customer(customer_id=customer_id)
```

Check before building:

```bash
cd order-application
uv run ruff check . && uv run ruff format --check . && uv run ty check .
cd ..
```

## 4. Run

```bash
docker compose up --build --wait
docker compose exec order-database psql -U app -d orders_db -c "INSERT INTO \"Customer\" (id, name) VALUES (1, 'Ada')"
curl http://127.0.0.1:1000/customers/1    # {"id":1,"name":"Ada"}                                  200
curl http://127.0.0.1:1000/customers/2    # {"detail":"Not Found"}                                 404
curl http://127.0.0.1:1000/orders/1       # {"detail":"OrderRouter.get_order is not implemented"}  501
docker compose down -v
```

## 5. A model that fails validation

From the repository root:

```bash
ant -f build.xml -Dmodel.file=MicroServiceModels/MicroServiceModels.uml -Doutput.file=/tmp/mde-neg/system.yaml
```

The build stops with `Errors : 8` and `BUILD FAILED`; no IR is written, so nothing is
generated.
