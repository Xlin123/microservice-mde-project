"""Generated Python names are valid and never collide."""

import pydantic
import pytest
from conftest import CUSTOMER, REPOSITORY, ROUTER, SERVICE, dump, rename_class, rename_key

from microservice_generator.errors import IRError
from microservice_generator.layout import plan
from microservice_generator.loader import load_system
from microservice_generator.naming import PYDANTIC_RESERVED, snake_case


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
