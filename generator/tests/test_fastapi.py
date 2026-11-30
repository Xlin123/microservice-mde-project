"""Generated FastAPI apps import, expose the modelled routes and type their parameters (#13)."""

import importlib
import subprocess
import sys

import fastapi
import pytest
from conftest import dump
from fastapi.testclient import TestClient

from microservice_generator.errors import IRError
from microservice_generator.layout import project_files
from microservice_generator.loader import load_system
from microservice_generator.naming import PYDANTIC_RESERVED, snake_case
from microservice_generator.writer import write_tree

PACKAGE = 'order_service'


def _forget_generated_modules() -> None:
    for name in [name for name in sys.modules if name == PACKAGE or name.startswith(f'{PACKAGE}.')]:
        del sys.modules[name]


@pytest.fixture
def generate(tmp_path):
    """Generate an IR into a fresh directory and make its packages importable."""
    output = tmp_path / 'out'

    def _generate(data: dict):
        write_tree(output, project_files(load_system(dump(data))))
        sys.path.insert(0, str(output))
        _forget_generated_modules()
        importlib.invalidate_caches()
        return output

    yield _generate
    if str(output) in sys.path:
        sys.path.remove(str(output))
    _forget_generated_modules()


@pytest.fixture
def client(generate, shop):
    generate(shop)
    return TestClient(importlib.import_module(f'{PACKAGE}.app.main').app)


def _add_route(shop: dict, method_id: str, route: dict) -> None:
    shop['classes']['orders_router']['methods'][method_id] = route


def test_app_imports_and_exposes_a_fastapi_instance(generate, shop):
    generate(shop)

    main = importlib.import_module(f'{PACKAGE}.app.main')

    assert isinstance(main.app, fastapi.FastAPI)


def test_router_has_the_modelled_prefix_and_is_included(generate, shop):
    generate(shop)

    router_module = importlib.import_module(f'{PACKAGE}.routers.orders_router')
    main = importlib.import_module(f'{PACKAGE}.app.main')

    assert isinstance(router_module.router, fastapi.APIRouter)
    assert router_module.router.prefix == '/orders'
    paths = TestClient(main.app).get('/openapi.json').json()['paths']
    tags = {tag for item in paths.values() for operation in item.values() for tag in operation['tags']}
    assert tags == {'OrdersRouter'}


def test_openapi_lists_exactly_the_modelled_operations(client):
    paths = client.get('/openapi.json').json()['paths']

    operations = {(method.upper(), path) for path, item in paths.items() for method in item}
    assert operations == {
        ('GET', '/orders/'),
        ('GET', '/orders/{order_id}'),
        ('POST', '/orders/'),
        ('DELETE', '/orders/{order_id}'),
    }


def test_path_parameters_are_typed(client):
    assert client.get('/orders/abc').status_code == 422


def test_unimplemented_routes_answer_501_naming_the_operation(client):
    response = client.get('/orders/1')

    assert response.status_code == 501
    assert response.json() == {'detail': 'OrdersRouter.getOrder is not implemented'}


def test_base_route_is_not_redirected(client):
    assert client.get('/orders', follow_redirects=False).status_code == 404
    assert client.get('/orders/', follow_redirects=False).status_code == 501


def test_route_without_return_answers_204(client):
    operation = client.get('/openapi.json').json()['paths']['/orders/{order_id}']['delete']

    assert list(operation['responses'])[0] == '204'


def test_non_path_primitive_inputs_are_query_parameters(client):
    operation = client.get('/openapi.json').json()['paths']['/orders/']['post']

    assert operation['parameters'] == [
        {
            'name': 'customer_id',
            'in': 'query',
            'required': True,
            'schema': {'type': 'integer', 'title': 'Customer Id'},
        }
    ]
    assert client.post('/orders/').status_code == 422
    assert client.post('/orders/?customer_id=1').status_code == 501


def test_optional_inputs_are_optional_query_parameters(generate, shop):
    _add_route(
        shop,
        'orders_router_search',
        {
            'name': 'searchOrders',
            'calls': ['order_service_list'],
            'http': {'method': 'GET', 'path': '/search'},
            'parameters': {'status': {'type': 'String', 'multiplicity': '0..1'}},
            'returns': {'type': 'order', 'multiplicity': '0..*'},
        },
    )
    generate(shop)
    client = TestClient(importlib.import_module(f'{PACKAGE}.app.main').app)

    (parameter,) = client.get('/openapi.json').json()['paths']['/orders/search']['get']['parameters']

    assert parameter['in'] == 'query'
    assert parameter['required'] is False
    assert client.get('/orders/search').status_code == 501


def test_entity_inputs_are_the_json_body(generate, shop):
    _add_route(
        shop,
        'orders_router_replace',
        {
            'name': 'replaceOrder',
            'calls': ['order_service_create'],
            'http': {'method': 'PUT', 'path': '/{order_id}'},
            'parameters': {'order_id': {'type': 'Integer'}, 'order': {'type': 'order'}},
            'returns': {'type': 'order'},
        },
    )
    generate(shop)
    client = TestClient(importlib.import_module(f'{PACKAGE}.app.main').app)

    operation = client.get('/openapi.json').json()['paths']['/orders/{order_id}']['put']

    assert operation['requestBody']['required'] is True
    assert client.put('/orders/1').status_code == 422
    body = {'id': 1, 'status': 'new', 'customer_id': 7}
    assert client.put('/orders/1', json=body).status_code == 501


def test_fixed_segments_are_registered_before_placeholders(generate, shop):
    _add_route(
        shop,
        'orders_router_latest',
        {
            'name': 'latestOrder',
            'calls': ['order_service_list'],
            'http': {'method': 'GET', 'path': '/latest'},
            'returns': {'type': 'order'},
        },
    )
    generate(shop)
    router = importlib.import_module(f'{PACKAGE}.routers.orders_router').router
    client = TestClient(importlib.import_module(f'{PACKAGE}.app.main').app)

    paths = [route.path for route in router.routes if 'GET' in route.methods]

    assert paths.index('/orders/latest') < paths.index('/orders/{order_id}')
    assert client.get('/orders/latest').json() == {'detail': 'OrdersRouter.latestOrder is not implemented'}


def test_entity_schemas_hold_columns_and_foreign_keys(generate, shop):
    shop['classes']['order']['associations']['order_customer']['multiplicity'] = '0..1'
    generate(shop)

    schemas = importlib.import_module(f'{PACKAGE}.schemas.entities')

    fields = schemas.OrderSchema.model_fields
    assert list(fields) == ['id', 'status', 'customer_id']
    assert fields['customer_id'].annotation == int | None
    assert not fields['customer_id'].is_required()
    assert 'customer' not in fields
    assert schemas.CustomerSchema.model_fields['nickname'].annotation == str | None


def test_handler_names_are_snake_case(generate, shop):
    output = generate(shop)

    source = (output / PACKAGE / 'routers' / 'orders_router.py').read_text(encoding='utf-8')

    assert 'def get_order(' in source
    assert 'def list_orders(' in source


def test_generated_code_passes_pyflakes(generate, shop):
    output = generate(shop)

    result = subprocess.run(
        [sys.executable, '-m', 'ruff', 'check', '--no-cache', '--select', 'F,E9,I', str(output)],
        capture_output=True,
        text=True,
    )

    assert result.returncode == 0, result.stdout


@pytest.mark.parametrize(
    ('name', 'expected'),
    [('getOrder', 'get_order'), ('OrdersRouter', 'orders_router'), ('HTTPServer', 'http_server')],
)
def test_snake_case(name, expected):
    assert snake_case(name) == expected


def test_rejects_route_names_that_collide_after_conversion(shop):
    shop['classes']['orders_router']['methods']['orders_router_list']['name'] = 'get_order'
    with pytest.raises(IRError, match="Python name 'get_order'"):
        project_files(load_system(dump(shop)))


def test_rejects_route_names_reserved_by_the_router_module(shop):
    shop['classes']['orders_router']['methods']['orders_router_list']['name'] = 'router'
    with pytest.raises(IRError, match='reserved'):
        project_files(load_system(dump(shop)))


def test_rejects_route_names_that_become_keywords(shop):
    shop['classes']['orders_router']['methods']['orders_router_list']['name'] = 'Class'
    with pytest.raises(IRError, match='not a usable Python identifier'):
        project_files(load_system(dump(shop)))


@pytest.mark.parametrize('column', ['json', 'model_dump'])
def test_rejects_columns_that_shadow_pydantic_attributes(shop, column):
    shop['classes']['customer']['attributes'][column] = {'type': 'String'}
    with pytest.raises(IRError, match='pydantic.BaseModel'):
        project_files(load_system(dump(shop)))


def test_reserved_names_cover_pydantic_base_model():
    import pydantic

    public = {name for name in dir(pydantic.BaseModel) if not name.startswith('_')}
    assert {name for name in public if not name.startswith('model_')} <= PYDANTIC_RESERVED
