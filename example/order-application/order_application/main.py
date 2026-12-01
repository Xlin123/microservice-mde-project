"""Entry point of OrderApplication: builds the implementations and the app.

Created once by microservice-generator and never overwritten: this file is yours.
Serve from the project directory, the one holding this package, with:

    uvicorn order_application.main:app
"""

import contextlib
from collections.abc import AsyncGenerator

from order_application_generated.app import create_app
from order_application_generated.db import models, session

from order_application import repositories, routers, services

order_database_engine = session.order_database_engine()
customer_repository = repositories.CustomerRepositoryImpl(order_database_engine=order_database_engine)
order_repostory = repositories.OrderRepostoryImpl(order_database_engine=order_database_engine)
pricing_service = services.PricingServiceImpl()
order_service = services.OrderServiceImpl(order_repostory=order_repostory, pricing_service=pricing_service)
customer_router = routers.CustomerRouterImpl(customer_repository=customer_repository)
order_router = routers.OrderRouterImpl(order_service=order_service)


@contextlib.asynccontextmanager
async def create_tables(_app: object) -> AsyncGenerator[None]:
    """Create missing tables when the server starts; existing tables are left as they are."""
    models.OrderDatabaseBase.metadata.create_all(order_database_engine)
    yield


app = create_app(customer_router=customer_router, order_router=order_router, lifespan=create_tables)
