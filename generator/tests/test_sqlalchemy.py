"""Generated SQLAlchemy models map types, keys and associations as mappings.md 4.6 and 4.7 specify (#15)."""

import importlib
import inspect

import pytest
import sqlalchemy
from conftest import (
    CUSTOMER,
    DB,
    GENERATED,
    ORDER,
    PACKAGE,
    REPOSITORY,
    SERVICE,
    dump,
    rename_class,
    rename_container,
    rename_key,
)
from fastapi.testclient import TestClient
from sqlalchemy import orm
from sqlalchemy.dialects import postgresql
from sqlalchemy.schema import CreateTable

from microservice_generator.errors import IRError
from microservice_generator.layout import plan
from microservice_generator.loader import load_system
from microservice_generator.naming import SQLALCHEMY_RESERVED


def _models(generate, shop):
    generate(shop)
    models = importlib.import_module(f'{GENERATED}.db.models')
    orm.configure_mappers()
    return models


def _ddl(table: sqlalchemy.Table) -> str:
    return str(CreateTable(table).compile(dialect=postgresql.dialect()))


def _column_type(column: sqlalchemy.Column) -> str:
    return column.type.compile(dialect=postgresql.dialect())


@pytest.mark.parametrize(
    ('attribute', 'uml', 'python', 'postgres'),
    [
        ('points', 'Integer', int, 'BIGINT'),
        ('handle', 'String', str, 'TEXT'),
        ('active', 'Boolean', bool, 'BOOLEAN'),
        ('balance', 'Real', float, 'DOUBLE PRECISION'),
    ],
)
def test_scalar_types_map_to_python_and_postgres(generate, shop, attribute, uml, python, postgres):
    shop['classes'][CUSTOMER]['attributes'][attribute] = {'type': uml}
    models = _models(generate, shop)

    column = models.Customer.__table__.c[attribute]

    assert _column_type(column) == postgres
    assert column.nullable is False
    assert models.Customer.__annotations__[attribute] == orm.Mapped[python]


def test_optional_attributes_are_nullable(generate, shop):
    models = _models(generate, shop)

    assert models.Customer.__table__.c.nickname.nullable is True
    assert models.Customer.__annotations__['nickname'] == orm.Mapped[str | None]


def test_identifying_attribute_is_the_only_primary_key_without_generated_values(generate, shop):
    models = _models(generate, shop)

    table = models.Customer.__table__
    assert [column.name for column in table.primary_key] == ['id']
    assert _column_type(table.c.id) == 'BIGINT'
    assert table.c.id.autoincrement is False
    assert 'IDENTITY' not in _ddl(table) and 'SERIAL' not in _ddl(table)


def test_required_reference_generates_a_not_null_restrict_foreign_key(generate, shop):
    models = _models(generate, shop)

    column = models.Order.__table__.c.customer_id
    (foreign_key,) = column.foreign_keys
    assert _column_type(column) == 'BIGINT'
    assert column.nullable is False
    assert foreign_key.target_fullname == 'Customer.id'
    assert foreign_key.ondelete == 'RESTRICT'
    assert not any(c.foreign_keys for c in models.Customer.__table__.columns)
    assert models.Order.customer.property.back_populates == 'orders'
    assert models.Customer.orders.property.back_populates == 'customer'
    assert models.Customer.orders.property.uselist is True


def test_optional_reference_generates_a_nullable_foreign_key(generate, shop):
    shop['classes'][ORDER]['associations']['customer']['multiplicity'] = '0..1'
    models = _models(generate, shop)

    column = models.Order.__table__.c.customer_id
    assert column.nullable is True
    assert next(iter(column.foreign_keys)).ondelete == 'RESTRICT'
    assert models.Order.__annotations__['customer_id'] == orm.Mapped[int | None]


def test_string_primary_key_gives_a_text_foreign_key(generate, shop):
    shop['classes'][CUSTOMER]['attributes']['id']['type'] = 'String'
    models = _models(generate, shop)

    column = models.Order.__table__.c.customer_id
    assert _column_type(column) == 'TEXT'
    assert models.Order.__annotations__['customer_id'] == orm.Mapped[str]


def test_table_names_keep_their_modelled_case(generate, shop):
    models = _models(generate, shop)

    assert _ddl(models.Order.__table__).strip().startswith('CREATE TABLE "Order"')


def test_self_reference_and_two_references_to_one_entity(generate, shop):
    order = shop['classes'][ORDER]
    order['associations']['parent'] = {
        'role': 'parent',
        'target': ORDER,
        'multiplicity': '0..1',
        'inverse': {'role': 'children', 'multiplicity': '0..*'},
    }
    order['associations']['referrer'] = {
        'role': 'referrer',
        'target': CUSTOMER,
        'multiplicity': '0..1',
        'inverse': {'role': 'referred_orders', 'multiplicity': '0..*'},
    }
    models = _models(generate, shop)

    columns = models.Order.__table__.c
    assert next(iter(columns.parent_id.foreign_keys)).target_fullname == 'Order.id'
    assert next(iter(columns.referrer_id.foreign_keys)).target_fullname == 'Customer.id'
    assert models.Order.children.property.back_populates == 'parent'
    assert models.Customer.referred_orders.property.back_populates == 'referrer'


def test_database_url_comes_only_from_the_environment(generate, shop, monkeypatch):
    output = generate(shop)
    session = importlib.import_module(f'{GENERATED}.db.session')

    monkeypatch.delenv('ORDERS_DB_URL', raising=False)
    with pytest.raises(session.MissingDatabaseUrl, match='ORDERS_DB_URL'):
        session.orders_db_engine()

    monkeypatch.setenv('ORDERS_DB_URL', 'postgresql+psycopg://user:secret@db.invalid/orders')
    engine = session.orders_db_engine()
    assert engine.url.host == 'db.invalid'
    engine.dispose()

    for path in (output / GENERATED / 'db').glob('*.py'):
        source = path.read_text(encoding='utf-8')
        assert '@' not in source, f'{path.name} looks like it embeds credentials'
        assert 'password' not in source.lower()


def test_startup_fails_without_database_configuration(generate, shop, monkeypatch):
    generate(shop)
    monkeypatch.delenv('ORDERS_DB_URL', raising=False)
    session = importlib.import_module(f'{GENERATED}.db.session')

    with pytest.raises(session.MissingDatabaseUrl, match='ORDERS_DB_URL'):
        importlib.import_module(f'{PACKAGE}.main')


def test_missing_url_error_does_not_reveal_other_environment(generate, shop, monkeypatch):
    generate(shop)
    session = importlib.import_module(f'{GENERATED}.db.session')
    monkeypatch.setenv('ORDERS_DB_URL', '')

    with pytest.raises(session.MissingDatabaseUrl) as raised:
        session.orders_db_engine()

    assert str(raised.value) == 'set ORDERS_DB_URL to the database URL, e.g. postgresql+psycopg://...'


@pytest.mark.parametrize('name', ['metadata', 'registry'])
def test_rejects_columns_that_shadow_declarative_base(shop, name):
    shop['classes'][CUSTOMER]['attributes'][name] = {'type': 'String'}
    with pytest.raises(IRError, match='orm.DeclarativeBase'):
        plan(load_system(dump(shop)))


def test_rejects_entity_names_reserved_in_the_models_module(shop):
    rename_class(shop, CUSTOMER, 'orders-db.OrdersDbBase')
    with pytest.raises(IRError, match='reserved in the generated db/models.py'):
        plan(load_system(dump(shop)))


def test_rejects_identifiers_postgres_would_truncate(shop):
    shop['classes'][CUSTOMER]['attributes']['a' * 64] = {'type': 'String'}
    with pytest.raises(IRError, match='63-byte'):
        plan(load_system(dump(shop)))


def test_rejects_role_colliding_with_a_foreign_key_column(shop):
    shop['classes'][ORDER]['associations']['customer_id'] = {
        'role': 'customer_id',
        'target': CUSTOMER,
        'inverse': {'role': 'referred_orders', 'multiplicity': '0..*'},
    }
    with pytest.raises(IRError, match="'customer_id'"):
        plan(load_system(dump(shop)))


def test_rejects_database_names_that_cannot_name_code(shop):
    rename_container(shop, DB, 'orders.db')
    with pytest.raises(IRError, match='cannot name generated code'):
        plan(load_system(dump(shop)))


def test_reserved_names_cover_declarative_base():
    public = {name for name in dir(orm.DeclarativeBase) if not name.startswith('_')}
    assert public <= SQLALCHEMY_RESERVED


@pytest.fixture
def database(postgres_url, generate, shop):
    """Generated models with their tables created in the test database, dropped afterwards."""
    models = _models(generate, shop)
    engine = sqlalchemy.create_engine(postgres_url)
    models.OrdersDbBase.metadata.create_all(engine)
    yield models, engine
    models.OrdersDbBase.metadata.drop_all(engine)
    engine.dispose()


def test_creates_the_expected_tables_in_postgres(database):
    _, engine = database
    inspector = sqlalchemy.inspect(engine)

    assert set(inspector.get_table_names()) == {'Customer', 'Order'}
    columns = {column['name']: column for column in inspector.get_columns('Order')}
    assert list(columns) == ['id', 'status', 'customer_id']
    assert columns['customer_id']['nullable'] is False
    assert isinstance(columns['customer_id']['type'], sqlalchemy.BigInteger)
    (foreign_key,) = inspector.get_foreign_keys('Order')
    assert foreign_key['referred_table'] == 'Customer'
    assert foreign_key['constrained_columns'] == ['customer_id']
    assert foreign_key['options'].get('ondelete') == 'RESTRICT'


def test_relationships_round_trip_through_postgres(database):
    models, engine = database

    with orm.Session(engine) as session:
        customer = models.Customer(id=1, email='a@example.com')
        session.add(models.Order(id=10, status='new', customer=customer))
        session.commit()

    with orm.Session(engine) as session:
        loaded = session.get(models.Customer, 1)
        assert [order.id for order in loaded.orders] == [10]
        assert loaded.orders[0].customer_id == 1


def test_deleting_a_referenced_customer_is_restricted(database):
    models, engine = database
    with orm.Session(engine) as session:
        session.add(models.Customer(id=1, email='a@example.com'))
        session.flush()
        session.add(models.Order(id=10, status='new', customer_id=1))
        session.commit()

    with engine.begin() as connection, pytest.raises(sqlalchemy.exc.IntegrityError, match='Order'):
        connection.execute(sqlalchemy.text('DELETE FROM "Customer" WHERE id = 1'))


def test_repositories_receive_the_engines_of_their_databases(generate, shop, monkeypatch):
    monkeypatch.setenv('ORDERS_DB_URL', 'postgresql+psycopg://app@db.invalid/orders')
    generate(shop)

    repositories = importlib.import_module(f'{GENERATED}.repositories')
    main = importlib.import_module(f'{PACKAGE}.main')

    parameters = inspect.signature(repositories.OrderRepository.__init__).parameters
    assert list(parameters) == ['self', 'orders_db_engine']
    assert isinstance(main.order_repository.orders_db_engine, sqlalchemy.Engine)
    assert main.order_repository.orders_db_engine.url.host == 'db.invalid'
    main.orders_db_engine.dispose()


def test_rejects_repository_methods_named_like_an_engine(shop):
    rename_key(shop['classes'][REPOSITORY]['methods'], 'find', 'ordersDbEngine')
    shop['classes'][SERVICE]['methods']['getOrder']['calls'] = [f'{REPOSITORY}.ordersDbEngine']
    with pytest.raises(IRError, match='attribute holding a dependency'):
        plan(load_system(dump(shop)))


def test_implemented_layers_serve_data_from_postgres(postgres_url, generate, shop, monkeypatch):
    """The three packages working together: generated abstractions, client logic, real database."""
    monkeypatch.setenv('ORDERS_DB_URL', postgres_url)
    generate(shop)
    models = importlib.import_module(f'{GENERATED}.db.models')
    schemas = importlib.import_module(f'{GENERATED}.schemas')
    session = importlib.import_module(f'{GENERATED}.db.session')
    create_app = importlib.import_module(f'{GENERATED}.app').create_app
    client_repositories = importlib.import_module(f'{PACKAGE}.repositories')
    client_services = importlib.import_module(f'{PACKAGE}.services')
    client_routers = importlib.import_module(f'{PACKAGE}.routers')

    class Repository(client_repositories.OrderRepositoryImpl):
        def find(self, *, order_id: int):
            with orm.Session(self.orders_db_engine) as db:
                order = db.get(models.Order, order_id)
                return None if order is None else schemas.OrderSchema.model_validate(order)

    class Service(client_services.OrderServiceImpl):
        def get_order(self, *, order_id: int):
            return self.order_repository.find(order_id=order_id)

    class Router(client_routers.OrdersRouterImpl):
        def get_order(self, *, order_id: int):
            return self.order_service.get_order(order_id=order_id)

    engine = session.orders_db_engine()
    models.OrdersDbBase.metadata.create_all(engine)
    try:
        with orm.Session(engine) as db:
            db.add(models.Order(id=7, status='paid', customer=models.Customer(id=1, email='a@example.com')))
            db.commit()
        app = create_app(
            orders_router=Router(order_service=Service(order_repository=Repository(orders_db_engine=engine)))
        )

        response = TestClient(app).get('/orders/7')

        assert response.json() == {'id': 7, 'status': 'paid', 'customer_id': 1}
    finally:
        models.OrdersDbBase.metadata.drop_all(engine)
        engine.dispose()
