"""Decision 30, amended for Docker secrets: URLs and passwords come only from the environment.

`<NAME>_URL` holds the URL; `<NAME>_PASSWORD_FILE`, if set, holds the password. No
error ever reveals a URL or a password.
"""

import importlib

import pytest
import sqlalchemy
from conftest import GENERATED

from microservice_generator.base.runtime import database

VARIABLE = 'ORDERS_DB_URL'
PASSWORD_FILE = 'ORDERS_DB_PASSWORD_FILE'
SECRET = 's3cret-value'


@pytest.fixture
def password_file(tmp_path, monkeypatch):
    path = tmp_path / 'orders-db-password'
    path.write_text(f'{SECRET}\n', encoding='utf-8')
    monkeypatch.setenv(PASSWORD_FILE, str(path))
    return path


def test_password_comes_from_the_password_file(monkeypatch, password_file):
    monkeypatch.setenv(VARIABLE, 'postgresql+psycopg://app@db.invalid/orders')

    assert database.url(VARIABLE).password == SECRET


def test_url_with_a_password_still_works_without_a_password_file(monkeypatch):
    monkeypatch.delenv(PASSWORD_FILE, raising=False)
    monkeypatch.setenv(VARIABLE, f'postgresql+psycopg://app:{SECRET}@db.invalid/orders')

    assert database.url(VARIABLE).password == SECRET


def test_a_password_in_both_places_is_refused_without_revealing_either(monkeypatch, password_file):
    monkeypatch.setenv(VARIABLE, 'postgresql+psycopg://app:other-value@db.invalid/orders')

    with pytest.raises(database.DatabaseConfigurationError, match=f'{VARIABLE} carries a password') as raised:
        database.url(VARIABLE)

    assert 'other-value' not in str(raised.value)
    assert SECRET not in str(raised.value)


@pytest.mark.parametrize(
    ('content', 'message'),
    [
        (b'', 'is empty'),
        (b'\n', 'is empty'),
        (b'x' * (database.MAX_PASSWORD_BYTES + 1), 'larger than'),
        (b'\xff', 'UTF-8'),
    ],
)
def test_unusable_password_files_are_errors_naming_variable_and_path(
    monkeypatch, password_file, content, message
):
    monkeypatch.setenv(VARIABLE, 'postgresql+psycopg://app@db.invalid/orders')
    password_file.write_bytes(content)

    with pytest.raises(database.DatabaseConfigurationError, match=message) as raised:
        database.url(VARIABLE)

    assert PASSWORD_FILE in str(raised.value) and str(password_file) in str(raised.value)


def test_a_missing_password_file_is_an_error_naming_variable_and_path(monkeypatch, tmp_path):
    missing = tmp_path / 'absent'
    monkeypatch.setenv(VARIABLE, 'postgresql+psycopg://app@db.invalid/orders')
    monkeypatch.setenv(PASSWORD_FILE, str(missing))

    with pytest.raises(
        database.DatabaseConfigurationError, match=f'cannot read {PASSWORD_FILE} at {missing}'
    ):
        database.url(VARIABLE)


def test_a_malformed_url_is_an_error_that_does_not_reveal_it(monkeypatch):
    monkeypatch.setenv(VARIABLE, f'not a url {SECRET}')

    with pytest.raises(
        database.DatabaseConfigurationError, match=f'{VARIABLE} is not a valid database URL'
    ) as raised:
        database.url(VARIABLE)

    assert SECRET not in str(raised.value)
    assert raised.value.__cause__ is None and raised.value.__suppress_context__


def test_generated_engines_connect_with_a_password_file(generate, shop, monkeypatch, tmp_path, postgres_url):
    generate(shop)
    url = sqlalchemy.make_url(postgres_url)
    secret = tmp_path / 'password'
    secret.write_text(f'{url.password}\n', encoding='utf-8')
    # URL.set(password=None) keeps the password, so rebuild the URL without one.
    without_password = sqlalchemy.URL.create(
        url.drivername, url.username, None, url.host, url.port, url.database
    )
    monkeypatch.setenv('ORDERS_DB_URL', without_password.render_as_string(hide_password=False))
    monkeypatch.setenv('ORDERS_DB_PASSWORD_FILE', str(secret))
    session = importlib.import_module(f'{GENERATED}.db.session')

    engine = session.orders_db_engine()
    try:
        with engine.connect() as connection:
            assert connection.execute(sqlalchemy.text('select 1')).scalar() == 1
    finally:
        engine.dispose()
