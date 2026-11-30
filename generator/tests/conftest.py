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
PACKAGE = 'order_service'
GENERATED = 'order_service_generated'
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


def _forget_generated_modules() -> None:
    for name in list(sys.modules):
        if name.split('.')[0] in (PACKAGE, GENERATED):
            del sys.modules[name]


@pytest.fixture
def generate(tmp_path):
    """Generate an IR into one output directory and make its packages importable.

    Calling it again regenerates into the same directory, as a second CLI run would.
    """
    output = tmp_path / 'out'

    def _generate(data: dict) -> Path:
        write_output(output, plan(load_system(dump(data))))
        if str(output) not in sys.path:
            sys.path.insert(0, str(output))
        _forget_generated_modules()
        importlib.invalidate_caches()
        return output

    yield _generate
    if str(output) in sys.path:
        sys.path.remove(str(output))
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
