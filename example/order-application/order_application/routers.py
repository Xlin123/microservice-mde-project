"""Implementations of OrderApplication's HTTP routers.

Created once by microservice-generator and never overwritten: this file is yours.
Each stub answers 501 until you implement it. The abstract signatures are in
order_application_generated.routers.
"""

from order_application_generated import routers, schemas
from order_application_generated.runtime.errors import NotImplementedOperation


class CustomerRouterImpl(routers.CustomerRouter):
    """Implements CustomerRouter."""

    def get_customer(self, *, customer_id: int) -> schemas.CustomerSchema | None:
        return self.customer_repository.find_customer(customer_id=customer_id)


class OrderRouterImpl(routers.OrderRouter):
    """Implements OrderRouter."""

    def get_order(self, *, order_id: int) -> schemas.OrderSchema | None:
        raise NotImplementedOperation('OrderRouter.get_order')

    def create_order(self, *, customer_id: int, total: float) -> schemas.OrderSchema:
        raise NotImplementedOperation('OrderRouter.create_order')
