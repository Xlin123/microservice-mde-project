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
PLACEHOLDER_URL = 'postgresql+psycopg://app@db.invalid/app'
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


def test_each_application_builds_and_serves_its_modelled_routes(projects, images, system):
    for service, project_dir in projects:
        application = next(a for a in system.applications if a.package_name == service.package)
        tag = images(service.project)
        built = _build(project_dir, service.generated_package, tag)
        assert built.returncode == 0, built.stdout + built.stderr

        environment = [
            argument
            for database in system.databases_of(application)
            for argument in ('--env', f'{url_variable(database)}={PLACEHOLDER_URL}')
        ]
        container = _run(
            'docker', 'run', '--detach', '--rm', *environment,
            '--publish', f'127.0.0.1::{application.ports.container}', tag,
        ).stdout.strip()  # fmt: skip
        assert container, f'{tag} did not start'
        try:
            published = _run('docker', 'port', container, f'{application.ports.container}/tcp').stdout
            openapi = _wait_for_openapi(published.splitlines()[0].rsplit(':', 1)[1])
            user = _run('docker', 'exec', container, 'id', '-u').stdout.strip()
        finally:
            _run('docker', 'stop', container)

        served = {path for path in openapi['paths']}
        modelled = {
            router.prefix + method.http.path
            for router in system.routers_of(application)
            for method in router.methods
        }
        assert served == modelled
        assert user != '0'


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
