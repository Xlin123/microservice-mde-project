"""The generated and client packages form a working FastAPI service (#13, #14).

Everything here imports and runs the generated code; nothing matches source text.
"""

import importlib
import inspect
import subprocess
import sys
import typing
from pathlib import Path

import fastapi
import pytest
from conftest import GENERATED, ORDER, PACKAGE, ROUTER, SERVICE, dump
from fastapi.testclient import TestClient

from microservice_generator.errors import IRError
from microservice_generator.layout import plan
from microservice_generator.loader import load_system

GENERATOR_CONFIG = Path(__file__).parent.parent / 'pyproject.toml'


def _import(module: str):
    return importlib.import_module(module)


def _scaffolded_client(generate, shop) -> TestClient:
    generate(shop)
    return TestClient(_import(f'{PACKAGE}.main').app)


def _openapi(client: TestClient) -> dict:
    return client.get('/openapi.json').json()['paths']


def _add_route(shop: dict, name: str, route: dict) -> None:
    shop['classes'][ROUTER]['methods'][name] = route


@pytest.fixture(autouse=True)
def database_url(monkeypatch):
    """A syntactically valid URL; nothing here connects, so the host need not exist."""
    monkeypatch.setenv('ORDERS_DB_URL', 'postgresql+psycopg://app@db.invalid/orders')


@pytest.fixture
def client(generate, shop):
    return _scaffolded_client(generate, shop)


def test_scaffolded_service_starts(client):
    assert isinstance(client.app, fastapi.FastAPI)


def test_openapi_lists_exactly_the_modelled_operations(client):
    operations = {(method.upper(), path) for path, item in _openapi(client).items() for method in item}

    assert operations == {
        ('GET', '/orders/'),
        ('GET', '/orders/{order_id}'),
        ('POST', '/orders/'),
        ('DELETE', '/orders/{order_id}'),
    }
    tags = {
        tag for item in _openapi(client).values() for operation in item.values() for tag in operation['tags']
    }
    assert tags == {'OrdersRouter'}


def test_unimplemented_operations_answer_501_naming_the_operation(client):
    response = client.get('/orders/1')

    assert response.status_code == 501
    assert response.json() == {'detail': 'OrdersRouter.getOrder is not implemented'}


def test_path_parameters_are_typed(client):
    assert client.get('/orders/abc').status_code == 422


def test_base_route_is_not_redirected(client):
    assert client.get('/orders', follow_redirects=False).status_code == 404
    assert client.get('/orders/', follow_redirects=False).status_code == 501


def test_route_without_return_answers_204(client):
    operation = _openapi(client)['/orders/{order_id}']['delete']

    assert list(operation['responses'])[0] == '204'


def _client_with_optional_result(generate, shop, result_for) -> TestClient:
    """A service whose `findOrder` route returns an Order at 0..1, answered by `result_for`."""
    _add_route(
        shop,
        'findOrder',
        {
            'calls': [f'{SERVICE}.getOrder'],
            'http': {'method': 'GET', 'path': '/find/{order_id}'},
            'parameters': {'order_id': {'type': 'Integer'}},
            'returns': {'type': ORDER, 'multiplicity': '0..1'},
        },
    )
    generate(shop)
    schemas = _import(f'{GENERATED}.schemas')

    class Router(_import(f'{PACKAGE}.routers').OrdersRouterImpl):
        def find_order(self, *, order_id: int):
            return result_for(schemas, order_id)

    return TestClient(_import(f'{GENERATED}.app').create_app(orders_router=Router(order_service=None)))


def test_optional_result_answers_404_when_none(generate, shop):
    client = _client_with_optional_result(generate, shop, lambda schemas, order_id: None)

    response = client.get('/orders/find/5')

    assert response.status_code == 404
    assert response.json() == {'detail': 'Not Found'}


def test_optional_result_answers_200_with_the_body_when_present(generate, shop):
    client = _client_with_optional_result(
        generate,
        shop,
        lambda schemas, order_id: schemas.OrderSchema(id=order_id, status='new', customer_id=7),
    )

    response = client.get('/orders/find/5')

    assert response.status_code == 200
    assert response.json() == {'id': 5, 'status': 'new', 'customer_id': 7}


def test_optional_result_is_documented_as_non_null_200_or_404(generate, shop):
    client = _client_with_optional_result(generate, shop, lambda schemas, order_id: None)

    responses = _openapi(client)['/orders/find/{order_id}']['get']['responses']

    assert responses['200']['content']['application/json']['schema'] == {
        '$ref': '#/components/schemas/OrderSchema'
    }
    assert '404' in responses


def test_optional_result_forwards_a_parameter_named_like_the_helpers_own(generate, shop):
    _add_route(
        shop,
        'findOrder',
        {
            'calls': [f'{SERVICE}.getOrder'],
            'http': {'method': 'GET', 'path': '/find/{operation}'},
            'parameters': {'operation': {'type': 'Integer'}},
            'returns': {'type': ORDER, 'multiplicity': '0..1'},
        },
    )
    generate(shop)
    schemas = _import(f'{GENERATED}.schemas')

    class Router(_import(f'{PACKAGE}.routers').OrdersRouterImpl):
        def find_order(self, *, operation: int):
            return schemas.OrderSchema(id=operation, status='new', customer_id=7)

    client = TestClient(_import(f'{GENERATED}.app').create_app(orders_router=Router(order_service=None)))

    assert client.get('/orders/find/5').json() == {'id': 5, 'status': 'new', 'customer_id': 7}


def test_required_result_has_no_404_response(client):
    assert '404' not in _openapi(client)['/orders/{order_id}']['get']['responses']


def test_non_path_primitive_inputs_are_required_query_parameters(client):
    (parameter,) = _openapi(client)['/orders/']['post']['parameters']

    assert (parameter['name'], parameter['in'], parameter['required']) == ('customer_id', 'query', True)
    assert client.post('/orders/').status_code == 422
    assert client.post('/orders/?customer_id=1').status_code == 501


def test_optional_inputs_are_optional_query_parameters(generate, shop):
    _add_route(
        shop,
        'searchOrders',
        {
            'calls': ['order-service.OrderService.listOrders'],
            'http': {'method': 'GET', 'path': '/search'},
            'parameters': {'status': {'type': 'String', 'multiplicity': '0..1'}},
            'returns': {'type': ORDER, 'multiplicity': '0..*'},
        },
    )
    client = _scaffolded_client(generate, shop)

    (parameter,) = _openapi(client)['/orders/search']['get']['parameters']

    assert (parameter['in'], parameter['required']) == ('query', False)
    assert client.get('/orders/search').status_code == 501


def test_entity_inputs_are_the_json_body(generate, shop):
    _add_route(
        shop,
        'replaceOrder',
        {
            'calls': [f'{SERVICE}.createOrder'],
            'http': {'method': 'PUT', 'path': '/{order_id}'},
            'parameters': {'order_id': {'type': 'Integer'}, 'order': {'type': ORDER}},
            'returns': {'type': ORDER},
        },
    )
    client = _scaffolded_client(generate, shop)

    assert _openapi(client)['/orders/{order_id}']['put']['requestBody']['required'] is True
    assert client.put('/orders/1').status_code == 422
    assert client.put('/orders/1', json={'id': 1, 'status': 'new', 'customer_id': 7}).status_code == 501


def test_fixed_segments_are_registered_before_placeholders(generate, shop):
    _add_route(
        shop,
        'latestOrder',
        {
            'calls': ['order-service.OrderService.listOrders'],
            'http': {'method': 'GET', 'path': '/latest'},
            'returns': {'type': ORDER},
        },
    )
    client = _scaffolded_client(generate, shop)

    assert client.get('/orders/latest').json() == {'detail': 'OrdersRouter.latestOrder is not implemented'}


def test_implemented_routes_delegate_to_the_implementation(generate, shop):
    generate(shop)
    schemas = _import(f'{GENERATED}.schemas')
    app_module = _import(f'{GENERATED}.app')
    services = _import(f'{PACKAGE}.services')
    repositories = _import(f'{PACKAGE}.repositories')

    class Router(_import(f'{PACKAGE}.routers').OrdersRouterImpl):
        def get_order(self, *, order_id: int):
            return schemas.OrderSchema(id=order_id, status='new', customer_id=7)

    repository = repositories.OrderRepositoryImpl(orders_db_engine=None)
    service = services.OrderServiceImpl(order_repository=repository)
    client = TestClient(app_module.create_app(orders_router=Router(order_service=service)))

    assert client.get('/orders/5').json() == {'id': 5, 'status': 'new', 'customer_id': 7}
    assert isinstance(service, _import(f'{GENERATED}.services').OrderService)


def test_http_interface_follows_the_model_not_the_implementation(generate, shop):
    generate(shop)
    app_module = _import(f'{GENERATED}.app')
    base = _import(f'{PACKAGE}.routers').OrdersRouterImpl

    class Drifted(base):
        def get_order(self, *, order_id: str, extra: str = 'x'):
            return {'id': 1, 'status': 's', 'customer_id': 2}

    client = TestClient(app_module.create_app(orders_router=Drifted(order_service=None)))

    assert [p['name'] for p in _openapi(client)['/orders/{order_id}']['get']['parameters']] == ['order_id']
    assert client.get('/orders/abc').status_code == 422


def test_other_not_implemented_errors_stay_500_without_detail(generate, shop):
    generate(shop)
    app_module = _import(f'{GENERATED}.app')

    class Leaky(_import(f'{PACKAGE}.routers').OrdersRouterImpl):
        def get_order(self, *, order_id: int):
            raise NotImplementedError('internal detail')

    client = TestClient(
        app_module.create_app(orders_router=Leaky(order_service=None)), raise_server_exceptions=False
    )
    response = client.get('/orders/1')

    assert response.status_code == 500
    assert 'internal detail' not in response.text


def test_builders_reject_objects_that_are_not_the_router(generate, shop):
    generate(shop)
    routers = _import(f'{GENERATED}.routers')

    with pytest.raises(TypeError, match='expected an instance of OrdersRouter'):
        routers.build_orders_router(object())


def test_generated_classes_are_abstract_with_the_modelled_signatures(generate, shop):
    generate(shop)
    services = _import(f'{GENERATED}.services')
    repositories = _import(f'{GENERATED}.repositories')

    assert services.OrderService.__abstractmethods__ == {
        'list_orders',
        'get_order',
        'create_order',
        'delete_order',
    }
    assert repositories.OrderRepository.__abstractmethods__ == {'find_all', 'find', 'save', 'delete'}
    schemas = _import(f'{GENERATED}.schemas')
    hints = typing.get_type_hints(services.OrderService.list_orders)
    assert hints == {'status': str | None, 'return': list[schemas.OrderSchema]}
    (status,) = list(inspect.signature(services.OrderService.list_orders).parameters.values())[1:]
    assert (status.kind, status.default) == (inspect.Parameter.KEYWORD_ONLY, None)
    with pytest.raises(TypeError):
        services.OrderService(order_repository=None)


def test_constructors_take_the_modelled_dependencies(generate, shop):
    generate(shop)
    services = _import(f'{GENERATED}.services')

    assert list(inspect.signature(services.OrderService.__init__).parameters) == ['self', 'order_repository']


def test_service_to_service_dependencies_are_built_in_order(generate, shop):
    shop['classes']['order-service.PricingService'] = {
        'kind': 'service',
        'container': 'order-service',
        'methods': {'total': {'returns': {'type': 'Real'}}},
    }
    order_service = shop['classes'][SERVICE]
    order_service['depends_on'].append('order-service.PricingService')
    order_service['methods']['createOrder']['calls'].append('order-service.PricingService.total')
    # PricingService is declared after OrderService, so main.py must reorder them.
    client = _scaffolded_client(generate, shop)
    main = _import(f'{PACKAGE}.main')

    assert isinstance(main.order_service.pricing_service, _import(f'{GENERATED}.services').PricingService)
    assert client.post('/orders/?customer_id=1').status_code == 501


def test_rejects_cyclic_service_dependencies(shop):
    shop['classes']['order-service.PricingService'] = {
        'kind': 'service',
        'container': 'order-service',
        'depends_on': [SERVICE],
        'methods': {'total': {'calls': [f'{SERVICE}.getOrder']}},
    }
    order_service = shop['classes'][SERVICE]
    order_service['depends_on'].append('order-service.PricingService')
    order_service['methods']['createOrder']['calls'].append('order-service.PricingService.total')

    with pytest.raises(IRError, match='cycle'):
        plan(load_system(dump(shop)))


def test_regeneration_keeps_client_code_and_reports_new_abstract_methods(generate, shop):
    output = generate(shop)
    services_file = output / PACKAGE / 'services.py'
    services_file.write_text(services_file.read_text(encoding='utf-8') + '\n# my edit\n', encoding='utf-8')
    shop['classes'][SERVICE]['methods']['countOrders'] = {
        'calls': ['order-service.OrderRepository.findAll'],
        'returns': {'type': 'Integer'},
    }

    generate(shop)

    assert services_file.read_text(encoding='utf-8').endswith('# my edit\n')
    assert 'count_orders' in _import(f'{GENERATED}.services').OrderService.__abstractmethods__
    with pytest.raises(TypeError, match='count_orders'):
        _import(f'{PACKAGE}.main')


def test_generated_and_client_code_pass_ruff(generate, shop):
    output = generate(shop)

    for command in (['check'], ['format', '--check']):
        result = subprocess.run(
            [
                sys.executable,
                '-m',
                'ruff',
                *command,
                '--no-cache',
                '--config',
                str(GENERATOR_CONFIG),
                str(output),
            ],
            capture_output=True,
            text=True,
        )
        assert result.returncode == 0, result.stdout + result.stderr


@pytest.mark.parametrize(
    ('name', 'parameter'),
    [
        ('findOrder', 'order_id'),
        ('findTheOrderPlacedMostRecentlyByThisCustomer', 'customer_identifier_value'),
    ],
)
def test_optional_result_routes_pass_ruff(generate, shop, name, parameter):
    _add_route(
        shop,
        name,
        {
            'calls': [f'{SERVICE}.getOrder'],
            'http': {'method': 'GET', 'path': f'/find/{{{parameter}}}'},
            'parameters': {parameter: {'type': 'Integer'}},
            'returns': {'type': ORDER, 'multiplicity': '0..1'},
        },
    )
    output = generate(shop)

    for command in (['check'], ['format', '--check']):
        result = subprocess.run(
            [
                sys.executable,
                '-m',
                'ruff',
                *command,
                '--no-cache',
                '--config',
                str(GENERATOR_CONFIG),
                str(output),
            ],
            capture_output=True,
            text=True,
        )
        assert result.returncode == 0, result.stdout + result.stderr


def test_entity_schemas_hold_columns_and_foreign_keys(generate, shop):
    shop['classes'][ORDER]['associations']['customer']['multiplicity'] = '0..1'
    generate(shop)

    schemas = _import(f'{GENERATED}.schemas')

    fields = schemas.OrderSchema.model_fields
    assert list(fields) == ['id', 'status', 'customer_id']
    assert fields['customer_id'].annotation == int | None
    assert not fields['customer_id'].is_required()
    assert 'customer' not in fields


def test_application_without_classes_still_runs(generate, shop):
    shop['classes'] = {name: cls for name, cls in shop['classes'].items() if cls['kind'] == 'entity'}
    output = generate(shop)

    client = TestClient(_import(f'{PACKAGE}.main').app)

    assert _openapi(client) == {}
    result = subprocess.run(
        [sys.executable, '-m', 'ruff', 'check', '--no-cache', '--config', str(GENERATOR_CONFIG), str(output)],
        capture_output=True,
        text=True,
    )
    assert result.returncode == 0, result.stdout
