import copy
import importlib
import secrets
import shutil
import subprocess
import sys
import time
from pathlib import Path

import pytest
import yaml

from microservice_generator.layout import plan
from microservice_generator.loader import load_system
from microservice_generator.writer import write_output

SHOP_PATH = Path(__file__).parent / 'fixtures' / 'shop.yaml'
PROJECT = 'order-service'
PACKAGE = 'order_service'
GENERATED = 'order_service_generated'
APP = 'order-service'
DB = 'orders-db'
ROUTER = 'order-service.OrdersRouter'
SERVICE = 'order-service.OrderService'
REPOSITORY = 'order-service.OrderRepository'
CUSTOMER = 'orders-db.Customer'
ORDER = 'orders-db.Order'
POSTGRES_IMAGE = 'postgres:17-alpine'
POSTGRES_READY_TIMEOUT_S = 60


@pytest.fixture
def shop_path() -> Path:
    return SHOP_PATH


@pytest.fixture
def shop() -> dict:
    """A fresh, mutable copy of the shop IR as plain data."""
    return copy.deepcopy(yaml.safe_load(SHOP_PATH.read_text(encoding='utf-8')))


def dump(data: dict) -> str:
    return yaml.safe_dump(data, sort_keys=False)


def rename_key(mapping: dict, old: str, new: str) -> None:
    """Rename a key in place, keeping its position, since the IR's order is significant."""
    items = list(mapping.items())
    mapping.clear()
    mapping.update((new if key == old else key, value) for key, value in items)


def rename_class(data: dict, old: str, new: str) -> None:
    """Rename a class key and every qualified reference to it or to its methods."""
    rename_key(data['classes'], old, new)
    _replace_references(
        data, lambda text: new + text[len(old) :] if text == old or text.startswith(f'{old}.') else text
    )


def rename_container(data: dict, old: str, new: str) -> None:
    """Rename a container and every reference to it, escaping `.` in qualified names."""
    escaped = new.replace('\\', '\\\\').replace('.', '\\.')
    rename_key(data['containers'], old, new)
    for key in [key for key in data['classes'] if key.startswith(f'{old}.')]:
        rename_key(data['classes'], key, escaped + key[len(old) :])
    _replace_references(data, lambda text: escaped + text[len(old) :] if text.startswith(f'{old}.') else text)
    for value in (*data['containers'].values(), *data['classes'].values()):
        if value.get('container') == old:
            value['container'] = new
        if 'depends_on' in value:
            value['depends_on'] = [new if item == old else item for item in value['depends_on']]


def _replace_references(node: object, replace) -> None:
    """Apply `replace` to every qualified reference: types, targets, depends_on and calls."""
    if not isinstance(node, dict):
        return
    for key, value in node.items():
        if key in ('type', 'target') and isinstance(value, str):
            node[key] = replace(value)
        elif key in ('depends_on', 'calls') and isinstance(value, list):
            node[key] = [replace(item) for item in value]
        else:
            _replace_references(value, replace)


def _forget_generated_modules() -> None:
    for name in list(sys.modules):
        if name.split('.')[0] in (PACKAGE, GENERATED):
            del sys.modules[name]


@pytest.fixture
def generate(tmp_path):
    """Generate an IR into one output directory and make the shop's packages importable.

    Returns the order-service project directory, which holds both packages. Calling it
    again regenerates into the same directory, as a second CLI run would.
    """
    project = tmp_path / 'out' / PROJECT

    def _generate(data: dict) -> Path:
        write_output(project.parent, plan(load_system(dump(data))))
        if str(project) not in sys.path:
            sys.path.insert(0, str(project))
        _forget_generated_modules()
        importlib.invalidate_caches()
        return project

    yield _generate
    if str(project) in sys.path:
        sys.path.remove(str(project))
    _forget_generated_modules()


def _docker(*arguments: str) -> str:
    return subprocess.run(
        ['docker', *arguments], check=True, capture_output=True, text=True, timeout=300
    ).stdout.strip()


@pytest.fixture(scope='session')
def postgres_url():
    """URL of a throwaway PostgreSQL container, removed after the test session.

    The password is random per session and the port is bound to localhost only.
    """
    if shutil.which('docker') is None:
        pytest.skip('docker is required for the PostgreSQL tests')
    name = f'microservice-generator-test-{secrets.token_hex(4)}'
    password = secrets.token_hex(16)
    _docker(
        'run', '--detach', '--rm', '--name', name, '--env', f'POSTGRES_PASSWORD={password}',
        '--publish', '127.0.0.1::5432', POSTGRES_IMAGE,
    )  # fmt: skip
    try:
        port = _docker('port', name, '5432/tcp').splitlines()[0].rsplit(':', 1)[1]
        # The image's init phase listens on a Unix socket only, so a TCP check passes
        # only once the real server is up.
        deadline = time.monotonic() + POSTGRES_READY_TIMEOUT_S
        while subprocess.run(
            ['docker', 'exec', name, 'pg_isready', '--host', '127.0.0.1', '--quiet'], check=False
        ).returncode:
            if time.monotonic() > deadline:
                raise TimeoutError(f'PostgreSQL in {name} was not ready after {POSTGRES_READY_TIMEOUT_S}s')
            time.sleep(0.5)
        yield f'postgresql+psycopg://postgres:{password}@127.0.0.1:{port}/postgres'
    finally:
        _docker('rm', '--force', name)
