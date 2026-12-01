"""Implementations of OrderApplication's business services.

Created once by microservice-generator and never overwritten: this file is yours.
Each stub answers 501 until you implement it. The abstract signatures are in
order_application_generated.services.
"""

from order_application_generated import schemas, services
from order_application_generated.runtime.errors import NotImplementedOperation


class PricingServiceImpl(services.PricingService):
    """Implements PricingService."""

    def calculate_total(self, *, total: float) -> float:
        raise NotImplementedOperation('PricingService.calculate_total')


class OrderServiceImpl(services.OrderService):
    """Implements OrderService."""

    def get_order(self, *, order_id: int, result: schemas.OrderSchema | None = None) -> None:
        raise NotImplementedOperation('OrderService.get_order')

    def create_order(self, *, customer_id: int) -> schemas.OrderSchema:
        raise NotImplementedOperation('OrderService.create_order')
