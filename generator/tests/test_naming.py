"""Generated Python names are valid and never collide."""

import pydantic
import pytest
from conftest import (
    APP,
    CUSTOMER,
    REPOSITORY,
    ROUTER,
    SERVICE,
    dump,
    rename_class,
    rename_container,
    rename_key,
)

from microservice_generator.errors import IRError
from microservice_generator.layout import plan
from microservice_generator.loader import load_system
from microservice_generator.naming import PYDANTIC_RESERVED, snake_case
from microservice_generator.syntax import project_name


@pytest.mark.parametrize(
    ('name', 'expected'),
    [('getOrder', 'get_order'), ('OrdersRouter', 'orders_router'), ('HTTPServer', 'http_server')],
)
def test_snake_case(name, expected):
    assert snake_case(name) == expected


def test_rejects_route_names_that_collide_after_conversion(shop):
    rename_key(shop['classes'][ROUTER]['methods'], 'listOrders', 'get_order')
    with pytest.raises(IRError, match="Python name 'get_order'"):
        plan(load_system(dump(shop)))


def test_rejects_route_names_reserved_by_the_router_module(shop):
    rename_key(shop['classes'][ROUTER]['methods'], 'listOrders', 'router')
    with pytest.raises(IRError, match='reserved'):
        plan(load_system(dump(shop)))


def test_rejects_route_names_that_become_keywords(shop):
    rename_key(shop['classes'][ROUTER]['methods'], 'listOrders', 'Class')
    with pytest.raises(IRError, match='not a usable Python identifier'):
        plan(load_system(dump(shop)))


@pytest.mark.parametrize('column', ['json', 'model_dump'])
def test_rejects_columns_that_shadow_pydantic_attributes(shop, column):
    shop['classes'][CUSTOMER]['attributes'][column] = {'type': 'String'}
    with pytest.raises(IRError, match='pydantic.BaseModel'):
        plan(load_system(dump(shop)))


def test_reserved_names_cover_pydantic_base_model():
    public = {name for name in dir(pydantic.BaseModel) if not name.startswith('_')}
    assert {name for name in public if not name.startswith('model_')} <= PYDANTIC_RESERVED


def test_rejects_methods_named_like_a_dependency_attribute(shop):
    rename_key(shop['classes'][SERVICE]['methods'], 'getOrder', 'orderRepository')
    shop['classes'][ROUTER]['methods']['getOrder']['calls'] = [f'{SERVICE}.orderRepository']
    with pytest.raises(IRError, match='attribute holding a dependency'):
        plan(load_system(dump(shop)))


@pytest.mark.parametrize('name', ['implementation', 'self'])
def test_rejects_parameter_names_used_by_generated_code(shop, name):
    method = shop['classes'][ROUTER]['methods']['createOrder']
    method['parameters'] = {name: {'type': 'Integer'}}
    with pytest.raises(IRError, match='reserved in generated code'):
        plan(load_system(dump(shop)))


def test_rejects_class_names_that_become_generated_module_names(shop):
    rename_class(shop, REPOSITORY, 'order-service.Routers')
    with pytest.raises(IRError, match="'routers' is reserved"):
        plan(load_system(dump(shop)))


@pytest.mark.parametrize(
    ('package', 'expected'),
    [
        ('order_application', 'order-application'),
        ('orders', 'orders'),
        ('orders_v2', 'orders-v2'),
        ('_orders', None),
        ('orders_', None),
        ('orders__v2', None),
    ],
)
def test_project_name(package, expected):
    assert project_name(package) == expected


def test_rejects_an_application_that_cannot_become_a_project_directory(shop):
    rename_container(shop, APP, '-order-service')
    with pytest.raises(IRError, match=r'containers\.-order-service.*cannot become a project directory'):
        plan(load_system(dump(shop)))
