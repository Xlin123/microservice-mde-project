"""Build and run the image of every application in output/system.yaml.

Needs Docker and uv, and the network unless uv's cache and Docker's image store are
warm: `uv lock` resolves the scaffolded pyproject.toml and the build pulls the pinned
base images. Every image and container is removed afterwards.
"""

import json
import re
import secrets
import shutil
import subprocess
import time
import urllib.error
import urllib.request
from pathlib import Path

import pytest

from microservice_generator.layout import plan
from microservice_generator.loader import load_system
from microservice_generator.naming import url_variable
from microservice_generator.writer import write_output

SYSTEM_YAML = Path(__file__).resolve().parents[2] / 'output' / 'system.yaml'
BUILD_TIMEOUT_S = 900
READY_TIMEOUT_S = 60
POSTGRES_IMAGE = 'postgres:17-alpine'
# A scaffolded stub whose declared return type is not None, so returning a string breaks it.
TYPED_STUB = re.compile(r"\) -> (?!None:)[^\n]+:\n(?P<body>        raise NotImplementedOperation\('[^']+'\))")


def _run(*command: str, cwd: Path | None = None, timeout: float = 300) -> subprocess.CompletedProcess:
    return subprocess.run(command, cwd=cwd, capture_output=True, text=True, timeout=timeout)


@pytest.fixture(scope='module')
def system():
    return load_system(SYSTEM_YAML.read_text(encoding='utf-8'))


@pytest.fixture
def projects(tmp_path, system):
    """(ServiceOutput, locked project directory) for each application."""
    if shutil.which('docker') is None or shutil.which('uv') is None:
        pytest.skip('docker and uv are required to build images')
    output = tmp_path / 'out'
    services = plan(system)
    write_output(output, services)
    for service in services:
        locked = _run('uv', 'lock', '--quiet', cwd=output / service.project)
        assert locked.returncode == 0, locked.stderr
    return [(service, output / service.project) for service in services]


@pytest.fixture
def images():
    """Tags to build under; each is removed after the test."""
    tags: list[str] = []

    def _tag(project: str) -> str:
        tags.append(f'microservice-generator-test/{project}:{secrets.token_hex(4)}')
        return tags[-1]

    yield _tag
    for tag in tags:
        _run('docker', 'image', 'rm', '--force', tag)


@pytest.fixture
def network():
    """A Docker network for one test; its containers are stopped and it is removed after."""
    name = f'microservice-generator-test-{secrets.token_hex(4)}'
    assert _run('docker', 'network', 'create', name).returncode == 0
    containers: list[str] = []
    yield name, containers
    for container in containers:
        _run('docker', 'stop', container)
    _run('docker', 'network', 'rm', name)


def _start_postgres(network: str, containers: list[str], hostname: str) -> tuple[str, str]:
    """Start PostgreSQL on `network` as `hostname`; return its container and a URL for the others."""
    password = secrets.token_hex(16)
    container = _run(
        'docker', 'run', '--detach', '--rm', '--network', network, '--network-alias', hostname,
        '--env', f'POSTGRES_PASSWORD={password}', POSTGRES_IMAGE,
    ).stdout.strip()  # fmt: skip
    assert container, 'PostgreSQL did not start'
    containers.append(container)
    deadline = time.monotonic() + READY_TIMEOUT_S
    # The image's init phase listens on a Unix socket only, so a TCP check passes only
    # once the real server is up.
    while _run('docker', 'exec', container, 'pg_isready', '-h', '127.0.0.1', '-U', 'postgres').returncode:
        assert time.monotonic() < deadline, 'PostgreSQL did not become ready'
        time.sleep(0.5)
    return container, f'postgresql+psycopg://postgres:{password}@{hostname}:5432/postgres'


def _build(project_dir: Path, generated_package: str, tag: str) -> subprocess.CompletedProcess:
    return _run(
        'docker', 'build', '--progress=plain', '-f', f'{generated_package}/Dockerfile', '-t', tag, '.',
        cwd=project_dir, timeout=BUILD_TIMEOUT_S,
    )  # fmt: skip


def _wait_for_openapi(port: str) -> dict:
    deadline = time.monotonic() + READY_TIMEOUT_S
    while True:
        try:
            with urllib.request.urlopen(f'http://127.0.0.1:{port}/openapi.json', timeout=5) as response:
                return json.load(response)
        except (urllib.error.URLError, ConnectionError):
            if time.monotonic() > deadline:
                raise
            time.sleep(0.5)


def test_each_application_builds_and_serves_its_modelled_routes(projects, images, system, network):
    network_name, containers = network
    for service, project_dir in projects:
        application = next(a for a in system.applications if a.package_name == service.package)
        tag = images(service.project)
        built = _build(project_dir, service.generated_package, tag)
        assert built.returncode == 0, built.stdout + built.stderr

        databases = {
            database: _start_postgres(network_name, containers, f'db-{index}')
            for index, database in enumerate(system.databases_of(application))
        }
        environment = [
            argument
            for database, (_, url) in databases.items()
            for argument in ('--env', f'{url_variable(database)}={url}')
        ]
        container = _run(
            'docker', 'run', '--detach', '--rm', '--network', network_name, *environment,
            '--publish', f'127.0.0.1::{application.ports.container}', tag,
        ).stdout.strip()  # fmt: skip
        assert container, f'{tag} did not start'
        containers.append(container)
        published = _run('docker', 'port', container, f'{application.ports.container}/tcp').stdout
        openapi = _wait_for_openapi(published.splitlines()[0].rsplit(':', 1)[1])
        user = _run('docker', 'exec', container, 'id', '-u').stdout.strip()
        tables = {
            database: set(
                _run(
                    'docker', 'exec', database_container, 'psql', '-U', 'postgres', '-Atc',
                    "select tablename from pg_tables where schemaname = 'public'",
                ).stdout.split()
            )
            for database, (database_container, _) in databases.items()
        }  # fmt: skip

        served = {path for path in openapi['paths']}
        modelled = {
            router.prefix + method.http.path
            for router in system.routers_of(application)
            for method in router.methods
        }
        assert served == modelled
        assert user != '0'
        for database, names in tables.items():
            assert names == {entity.name for entity in system.entities if entity.container_id == database.id}


def test_a_type_error_in_client_code_fails_the_build(projects, images):
    service, project_dir = projects[0]
    routers = project_dir / service.package / 'routers.py'
    source = routers.read_text(encoding='utf-8')
    stub = TYPED_STUB.search(source)
    assert stub, 'no scaffolded stub with a typed return to break'
    start, end = stub.span('body')
    routers.write_text(
        source[:start] + "        return 'not the modelled type'" + source[end:], encoding='utf-8'
    )
    tag = images(service.project)

    built = _build(project_dir, service.generated_package, tag)

    assert built.returncode != 0
    assert 'invalid-' in built.stdout + built.stderr
    assert _run('docker', 'image', 'inspect', tag).returncode != 0
