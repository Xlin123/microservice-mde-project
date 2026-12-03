# Example: OrderApplication end to end

Generated from `output/system.yaml` (the `OrderMicroserviceDemo` model). No application
code is committed: `make generate` writes the whole app as a skeleton whose routes answer
501, and section 3 has the code that implements `GET /customers/{customer_id}`.

The demo, from the repository root:

```bash
make demo            # skeleton: every route answers 501; opens /docs
                     # paste the two snippets from section 3
make demo            # implemented: /customers/1 answers 200, /customers/2 404
make example-reset   # remove the pasted code and go back to the skeleton
make demo-down       # stop it and delete the database
```

`make demo` detects the stage from `routers.py` and checks the matching status codes.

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

In `order-application/order_application/repositories.py`, replace the imports with:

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

In `order-application/order_application/routers.py`, replace `get_customer` in
`CustomerRouterImpl` with:

```python
    def get_customer(self, *, customer_id: int) -> schemas.CustomerSchema | None:
        return self.customer_repository.find_customer(customer_id=customer_id)
```

Check before building, from the repository root:

```bash
make lint-example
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
make negative
```

EVL reports 14 violations of 8 constraints and Ant stops with `BUILD FAILED`; no IR is
written, so nothing is generated. Calling Ant yourself needs absolute paths: a relative
`-Dmodel.file` breaks the profile references and reports unrelated errors.
