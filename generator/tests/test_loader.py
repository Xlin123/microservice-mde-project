import pytest
from conftest import CUSTOMER, DB, ORDER, REPOSITORY, ROUTER, SERVICE, dump, rename_key

from microservice_generator.errors import IRError
from microservice_generator.ir import EntityRef, HttpMethod, Multiplicity, Primitive
from microservice_generator.loader import load_system

ROUTER_AT = f'classes.{ROUTER}'


def test_loads_the_shop_ir(shop_path):
    system = load_system(shop_path.read_text(encoding='utf-8'))

    assert system.name == 'shop'
    (application,) = system.applications
    assert (application.id, application.package_name) == ('order-service', 'order_service')
    assert application.database_ids == (DB,)
    (router,) = system.routers_of(application)
    assert (router.id, router.name, router.prefix) == (ROUTER, 'OrdersRouter', '/orders')
    get_order = router.methods[1]
    assert (get_order.id, get_order.name) == (f'{ROUTER}.getOrder', 'getOrder')
    assert get_order.http.method is HttpMethod.GET
    assert get_order.http.path == '/{order_id}'
    assert get_order.parameters[0].type is Primitive.INTEGER
    assert get_order.returns.type == EntityRef(ORDER)
    assert get_order.calls == (f'{SERVICE}.getOrder',)
    assert [entity.name for entity in system.entities_of(application)] == ['Customer', 'Order']


def test_omitted_multiplicity_means_required(shop_path):
    system = load_system(shop_path.read_text(encoding='utf-8'))

    customer = system.entities[0]
    assert customer.attributes[1].multiplicity is Multiplicity.ONE
    assert customer.attributes[2].multiplicity is Multiplicity.OPTIONAL


def _assert_rejected(data: dict, location: str, fragment: str) -> None:
    with pytest.raises(IRError) as raised:
        load_system(dump(data))
    assert raised.value.location == location
    assert fragment in raised.value.message


def test_rejects_unknown_keys(shop):
    shop['classes'][ROUTER]['prefx'] = '/orders'
    _assert_rejected(shop, ROUTER_AT, "unknown key 'prefx'")


def test_rejects_the_old_name_field(shop):
    shop['classes'][ROUTER]['name'] = 'OrdersRouter'
    _assert_rejected(shop, ROUTER_AT, "unknown key 'name'")


def test_rejects_missing_required_keys(shop):
    del shop['containers'][DB]['volume']
    _assert_rejected(shop, f'containers.{DB}', "missing required key 'volume'")


def test_rejects_unsupported_version(shop):
    shop['version'] = '2.0'
    _assert_rejected(shop, 'version', 'must be "1.0"')


def test_rejects_unquoted_multiplicity(shop):
    shop['classes'][CUSTOMER]['attributes']['email']['multiplicity'] = 1
    _assert_rejected(shop, f'classes.{CUSTOMER}.attributes.email.multiplicity', 'quoted')


@pytest.mark.parametrize('type_name', ['Date', 'UnlimitedNatural', CUSTOMER])
def test_rejects_unsupported_attribute_types(shop, type_name):
    shop['classes'][CUSTOMER]['attributes']['email']['type'] = type_name
    _assert_rejected(
        shop, f'classes.{CUSTOMER}.attributes.email.type', 'must be String, Integer, Boolean or Real'
    )


def test_rejects_unknown_parameter_type(shop):
    shop['classes'][SERVICE]['methods']['getOrder']['parameters']['order_id']['type'] = 'orders-db.Date'
    _assert_rejected(shop, f'classes.{SERVICE}.methods.getOrder.parameters.order_id.type', 'CON-49')


def test_rejects_unqualified_entity_types(shop):
    shop['classes'][SERVICE]['methods']['getOrder']['returns']['type'] = 'Order'
    _assert_rejected(shop, f'classes.{SERVICE}.methods.getOrder.returns.type', 'qualified name')


def test_rejects_boolean_ports(shop):
    shop['containers'][DB]['ports']['host'] = True
    _assert_rejected(shop, f'containers.{DB}.ports.host', '1..65535')


def test_rejects_path_parameter_without_input(shop):
    shop['classes'][ROUTER]['methods']['getOrder']['http']['path'] = '/{id}'
    _assert_rejected(shop, f'{ROUTER_AT}.methods.getOrder.http.path', 'CON-08')


def test_rejects_optional_path_parameter(shop):
    method = shop['classes'][ROUTER]['methods']['getOrder']
    method['parameters']['order_id']['multiplicity'] = '0..1'
    _assert_rejected(shop, f'{ROUTER_AT}.methods.getOrder.parameters.order_id', 'CON-38')


@pytest.mark.parametrize(
    'prefix', ['orders', '/', '/orders/', '//orders', '/orders/..', '/{id}', '/a b', '/orders?x=1']
)
def test_rejects_invalid_router_prefixes(shop, prefix):
    shop['classes'][ROUTER]['prefix'] = prefix
    _assert_rejected(shop, f'{ROUTER_AT}.prefix', '')


def test_rejects_duplicate_routes_ignoring_parameter_names(shop):
    shop['classes'][ROUTER]['methods']['deleteOrder']['http'] = {'method': 'GET', 'path': '/{order_id}'}
    _assert_rejected(shop, f'{ROUTER_AT}.methods.deleteOrder', 'CON-29')


def test_rejects_router_reaching_two_repositories(shop):
    shop['classes']['order-service.AuditRepository'] = {
        'kind': 'repository',
        'container': 'order-service',
        'methods': {'log': {}},
    }
    shop['classes'][SERVICE]['depends_on'].append('order-service.AuditRepository')
    shop['classes'][SERVICE]['methods']['createOrder']['calls'].append('order-service.AuditRepository.log')
    _assert_rejected(shop, ROUTER_AT, 'CON-24')


def test_rejects_call_without_class_dependency(shop):
    shop['classes'][ROUTER]['methods']['getOrder']['calls'] = [f'{REPOSITORY}.find']
    _assert_rejected(shop, f'{ROUTER_AT}.methods.getOrder.calls', 'CON-23')


def test_rejects_calls_to_methods_that_do_not_exist(shop):
    shop['classes'][ROUTER]['methods']['getOrder']['calls'] = [f'{SERVICE}.missing']
    _assert_rejected(shop, f'{ROUTER_AT}.methods.getOrder.calls', 'CON-55')


def test_rejects_calls_that_are_not_method_names(shop):
    shop['classes'][ROUTER]['methods']['getOrder']['calls'] = [SERVICE]
    _assert_rejected(shop, f'{ROUTER_AT}.methods.getOrder.calls[0]', '<container>.<class>.<method>')


def test_rejects_class_dependency_without_call(shop):
    for method in shop['classes'][ROUTER]['methods'].values():
        method['calls'] = []
    _assert_rejected(shop, f'{ROUTER_AT}.depends_on', 'CON-22')


def test_rejects_entity_without_primary_key(shop):
    shop['classes'][CUSTOMER]['attributes']['id']['primary_key'] = False
    _assert_rejected(shop, f'classes.{CUSTOMER}.attributes', 'CON-11')


def test_rejects_real_primary_key(shop):
    shop['classes'][CUSTOMER]['attributes']['id']['type'] = 'Real'
    _assert_rejected(shop, f'classes.{CUSTOMER}.attributes.id', 'CON-41')


def test_rejects_colliding_foreign_key_column(shop):
    shop['classes'][ORDER]['attributes']['customer_id'] = {'type': 'Integer'}
    _assert_rejected(shop, f'classes.{ORDER}', 'CON-45')


def test_rejects_inverse_role_colliding_with_attribute(shop):
    shop['classes'][ORDER]['associations']['customer']['inverse']['role'] = 'email'
    _assert_rejected(shop, f'classes.{CUSTOMER}', 'CON-44')


def test_rejects_association_keyed_differently_from_its_role(shop):
    rename_key(shop['classes'][ORDER]['associations'], 'customer', 'buyer')
    _assert_rejected(shop, f'classes.{ORDER}.associations.buyer.role', "must equal its key 'buyer'")


@pytest.mark.parametrize('name', ['class', 'getOrder!', '__init__', 'naïve'])
def test_rejects_unusable_method_names(shop, name):
    rename_key(shop['classes'][ROUTER]['methods'], 'getOrder', name)
    _assert_rejected(shop, f'{ROUTER_AT}.methods.{name}', 'identifier')


def test_rejects_class_key_whose_container_differs(shop):
    shop['classes'][ROUTER]['container'] = 'orders-db'
    _assert_rejected(shop, f'{ROUTER_AT}.container', "must be 'order-service'")


@pytest.mark.parametrize(
    'key', ['OrdersRouter', 'order-service.api.OrdersRouter', 'order-service.', 'a\\b.C']
)
def test_rejects_malformed_class_keys(shop, key):
    rename_key(shop['classes'], ROUTER, key)
    _assert_rejected(shop, f'classes.{key}', 'qualified name')


@pytest.mark.parametrize('name', ['../escape', '/etc/passwd', 'order\\service', '.', 'class'])
def test_rejects_container_names_that_cannot_be_packages(shop, name):
    shop['containers'][name] = {'kind': 'application', 'ports': {'host': 8002, 'container': 8080}}
    _assert_rejected(shop, f'containers.{name}', 'cannot be a Python package name')


def test_rejects_containers_mapping_to_the_same_package(shop):
    shop['containers']['OrderService'] = {'kind': 'application', 'ports': {'host': 8002, 'container': 8080}}
    _assert_rejected(shop, 'containers', "package 'order_service'")


def test_escaped_dots_in_container_names_are_resolved(shop):
    shop['containers']['orders.v2'] = shop['containers'].pop(DB)
    shop['containers']['order-service']['depends_on'] = ['orders.v2']
    for entity in (CUSTOMER, ORDER):
        shop['classes'][entity]['container'] = 'orders.v2'
    text = dump(shop).replace('orders-db.', 'orders\\.v2.')

    system = load_system(text)

    order = system.entity('orders\\.v2.Order')
    assert (order.name, order.container_id) == ('Order', 'orders.v2')
    assert order.associations[0].target_id == 'orders\\.v2.Customer'
    assert system.routers[0].methods[1].returns.type == EntityRef('orders\\.v2.Order')
