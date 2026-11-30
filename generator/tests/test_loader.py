import pytest
from conftest import dump

from microservice_generator.errors import IRError
from microservice_generator.ir import EntityRef, HttpMethod, Multiplicity, Primitive
from microservice_generator.loader import load_system


def test_loads_the_shop_ir(shop_path):
    system = load_system(shop_path.read_text(encoding='utf-8'))

    assert system.name == 'shop'
    (application,) = system.applications
    assert application.package_name == 'order_service'
    assert application.database_ids == ('orders_db',)
    (router,) = system.routers_of(application)
    assert router.prefix == '/orders'
    get_order = router.methods[1]
    assert get_order.http.method is HttpMethod.GET
    assert get_order.http.path == '/{order_id}'
    assert get_order.parameters[0].type is Primitive.INTEGER
    assert get_order.returns.type == EntityRef('order')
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
    shop['classes']['orders_router']['prefx'] = '/orders'
    _assert_rejected(shop, 'classes.orders_router', "unknown key 'prefx'")


def test_rejects_missing_required_keys(shop):
    del shop['containers']['orders_db']['volume']
    _assert_rejected(shop, 'containers.orders_db', "missing required key 'volume'")


def test_rejects_unsupported_version(shop):
    shop['version'] = '2.0'
    _assert_rejected(shop, 'version', 'must be "1.0"')


def test_rejects_unquoted_multiplicity(shop):
    shop['classes']['customer']['attributes']['email']['multiplicity'] = 1
    _assert_rejected(shop, 'classes.customer.attributes.email.multiplicity', 'quoted')


@pytest.mark.parametrize('type_name', ['Date', 'UnlimitedNatural', 'customer'])
def test_rejects_unsupported_attribute_types(shop, type_name):
    shop['classes']['customer']['attributes']['email']['type'] = type_name
    _assert_rejected(
        shop, 'classes.customer.attributes.email.type', 'must be String, Integer, Boolean or Real'
    )


def test_rejects_unknown_parameter_type(shop):
    shop['classes']['order_service_class']['methods']['order_service_get']['parameters']['order_id'][
        'type'
    ] = 'Date'
    _assert_rejected(
        shop, 'classes.order_service_class.methods.order_service_get.parameters.order_id.type', 'CON-49'
    )


def test_rejects_boolean_ports(shop):
    shop['containers']['orders_db']['ports']['host'] = True
    _assert_rejected(shop, 'containers.orders_db.ports.host', '1..65535')


def test_rejects_path_parameter_without_input(shop):
    shop['classes']['orders_router']['methods']['orders_router_get']['http']['path'] = '/{id}'
    _assert_rejected(shop, 'classes.orders_router.methods.orders_router_get.http.path', 'CON-08')


def test_rejects_optional_path_parameter(shop):
    method = shop['classes']['orders_router']['methods']['orders_router_get']
    method['parameters']['order_id']['multiplicity'] = '0..1'
    _assert_rejected(shop, 'classes.orders_router.methods.orders_router_get.parameters.order_id', 'CON-38')


@pytest.mark.parametrize(
    'prefix', ['orders', '/', '/orders/', '//orders', '/orders/..', '/{id}', '/a b', '/orders?x=1']
)
def test_rejects_invalid_router_prefixes(shop, prefix):
    shop['classes']['orders_router']['prefix'] = prefix
    _assert_rejected(shop, 'classes.orders_router.prefix', '')


def test_rejects_duplicate_routes_ignoring_parameter_names(shop):
    methods = shop['classes']['orders_router']['methods']
    methods['orders_router_delete']['http'] = {'method': 'GET', 'path': '/{order_id}'}
    _assert_rejected(shop, 'classes.orders_router.methods.orders_router_delete', 'CON-29')


def test_rejects_router_reaching_two_repositories(shop):
    shop['classes']['audit_repository'] = {
        'name': 'AuditRepository',
        'kind': 'repository',
        'container': 'order_service',
        'methods': {'audit_repository_log': {'name': 'log'}},
    }
    shop['classes']['order_service_class']['depends_on'].append('audit_repository')
    shop['classes']['order_service_class']['methods']['order_service_create']['calls'].append(
        'audit_repository_log'
    )
    _assert_rejected(shop, 'classes.orders_router', 'CON-24')


def test_rejects_call_without_class_dependency(shop):
    shop['classes']['orders_router']['methods']['orders_router_get']['calls'] = ['order_repository_find']
    _assert_rejected(shop, 'classes.orders_router.methods.orders_router_get.calls', 'CON-23')


def test_rejects_class_dependency_without_call(shop):
    shop['classes']['orders_router']['methods']['orders_router_list']['calls'] = []
    shop['classes']['orders_router']['methods']['orders_router_get']['calls'] = []
    shop['classes']['orders_router']['methods']['orders_router_create']['calls'] = []
    shop['classes']['orders_router']['methods']['orders_router_delete']['calls'] = []
    _assert_rejected(shop, 'classes.orders_router.depends_on', 'CON-22')


def test_rejects_entity_without_primary_key(shop):
    shop['classes']['customer']['attributes']['id']['primary_key'] = False
    _assert_rejected(shop, 'classes.customer.attributes', 'CON-11')


def test_rejects_real_primary_key(shop):
    shop['classes']['customer']['attributes']['id']['type'] = 'Real'
    _assert_rejected(shop, 'classes.customer.attributes.id', 'CON-41')


def test_rejects_colliding_foreign_key_column(shop):
    shop['classes']['order']['attributes']['customer_id'] = {'type': 'Integer'}
    _assert_rejected(shop, 'classes.order', 'CON-45')


def test_rejects_inverse_role_colliding_with_attribute(shop):
    shop['classes']['order']['associations']['order_customer']['inverse']['role'] = 'email'
    _assert_rejected(shop, 'classes.customer', 'CON-44')


@pytest.mark.parametrize('name', ['class', 'getOrder!', '__init__', 'naïve'])
def test_rejects_unusable_method_names(shop, name):
    shop['classes']['orders_router']['methods']['orders_router_get']['name'] = name
    _assert_rejected(shop, 'classes.orders_router.methods.orders_router_get.name', 'identifier')


@pytest.mark.parametrize('name', ['../escape', '/etc/passwd', 'order\\service', '.', 'class'])
def test_rejects_container_names_that_cannot_be_packages(shop, name):
    shop['containers']['order_service']['name'] = name
    _assert_rejected(shop, 'containers.order_service.name', 'cannot be a Python package name')


def test_rejects_containers_mapping_to_the_same_package(shop):
    shop['containers']['order_service_copy'] = {
        'name': 'Order-Service',
        'kind': 'application',
        'ports': {'host': 8002, 'container': 8080},
    }
    _assert_rejected(shop, 'containers', "package 'order_service'")


def test_rejects_ids_repeated_across_sections(shop):
    shop['classes']['orders_db'] = shop['classes'].pop('order_repository')
    with pytest.raises(IRError, match='globally unique'):
        load_system(dump(shop))
