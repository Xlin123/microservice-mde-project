"""Implementations of OrderApplication's data-access repositories.

Created once by microservice-generator and never overwritten: this file is yours.
Each stub answers 501 until you implement it. The abstract signatures are in
order_application_generated.repositories.
"""

from sqlalchemy import orm

from order_application_generated import repositories, schemas
from order_application_generated.db import models
from order_application_generated.runtime.errors import NotImplementedOperation


class CustomerRepositoryImpl(repositories.CustomerRepository):
    """Implements CustomerRepository."""

    def find_customer(self, *, customer_id: int) -> schemas.CustomerSchema | None:
        with orm.Session(self.order_database_engine) as session:
            customer = session.get(models.Customer, customer_id)
            return None if customer is None else schemas.CustomerSchema.model_validate(customer)


class OrderRepostoryImpl(repositories.OrderRepostory):
    """Implements OrderRepostory."""

    def find_order(self, *, order_id: int) -> schemas.OrderSchema | None:
        raise NotImplementedOperation('OrderRepostory.find_order')

    def save_order(self, *, customer_id: int) -> schemas.OrderSchema:
        raise NotImplementedOperation('OrderRepostory.save_order')
