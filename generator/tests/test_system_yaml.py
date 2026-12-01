"""The generator works against output/system.yaml, the IR produced from the UML model.

That file is the source of truth. Expectations are derived from it, not hard-coded,
so these tests keep checking the right things as the model evolves.
"""

import importlib
import subprocess
import sys
from pathlib import Path

import pytest
import sqlalchemy
from fastapi.testclient import TestClient

from microservice_generator.ir import Primitive
from microservice_generator.layout import plan
from microservice_generator.loader import load_system
from microservice_generator.naming import base_class_name, url_variable
from microservice_generator.writer import write_output

SYSTEM_YAML = Path(__file__).resolve().parents[2] / 'output' / 'system.yaml'
GENERATOR_CONFIG = Path(__file__).resolve().parents[1] / 'pyproject.toml'


@pytest.fixture(scope='module')
def system():
    return load_system(SYSTEM_YAML.read_text(encoding='utf-8'))


@pytest.fixture
def generated(tmp_path, system, monkeypatch):
    """Generate system.yaml, make its packages importable, and point every database URL at nowhere."""
    output = tmp_path / 'out'
    services = plan(system)
    write_output(output, services)
    packages = {
        name
        for service in services
        for name in (service.generated_package, service.generated_package.removesuffix('_generated'))
    }
    for database in system.databases:
        monkeypatch.setenv(url_variable(database), 'postgresql+psycopg://app@db.invalid/app')
    for service in services:
        monkeypatch.syspath_prepend(str(output / service.project))
    yield output
    for name in [name for name in sys.modules if name.split('.')[0] in packages]:
        del sys.modules[name]


def _modelled_operations(system, application) -> set[tuple[str, str]]:
    return {
        (method.http.method.value, router.prefix + method.http.path)
        for router in system.routers_of(application)
        for method in router.methods
    }


def test_system_yaml_is_valid(system):
    assert system.applications, 'system.yaml models no application'


def test_generated_and_client_code_pass_ruff(generated):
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
                str(generated),
            ],
            capture_output=True,
            text=True,
        )
        assert result.returncode == 0, result.stdout + result.stderr


def test_every_application_serves_exactly_its_modelled_routes(generated, system):
    for application in system.applications:
        main = importlib.import_module(f'{application.package_name}.main')
        client = TestClient(main.app)

        paths = client.get('/openapi.json').json()['paths']
        served = {(method.upper(), path) for path, item in paths.items() for method in item}

        assert served == _modelled_operations(system, application), application.name


def test_scaffolded_routes_answer_501_naming_the_operation(generated, system):
    for application in system.applications:
        client = TestClient(importlib.import_module(f'{application.package_name}.main').app)
        for router in system.routers_of(application):
            for method in router.methods:
                if not all(isinstance(parameter.type, Primitive) for parameter in method.parameters):
                    continue  # Entity bodies are covered by the OpenAPI test above.
                # '1' is a valid String, Integer and Real; Boolean inputs accept it too.
                values = {parameter.name: '1' for parameter in method.parameters}
                path = (router.prefix + method.http.path).format(**values)
                query = {
                    name: value for name, value in values.items() if f'{{{name}}}' not in method.http.path
                }
                response = client.request(method.http.method.value, path, params=query)

                assert response.status_code == 501, (router.name, method.name, response.text)
                assert response.json() == {'detail': f'{router.name}.{method.name} is not implemented'}


def test_models_create_the_modelled_tables_in_postgres(postgres_url, generated, system):
    for application in system.applications:
        models = importlib.import_module(f'{application.package_name}_generated.db.models')
        for database in system.databases_of(application):
            base = getattr(models, base_class_name(database))
            assert set(base.metadata.tables) == {
                entity.name for entity in system.entities if entity.container_id == database.id
            }
            engine = sqlalchemy.create_engine(postgres_url)
            base.metadata.create_all(engine)
            try:
                inspector = sqlalchemy.inspect(engine)
                for entity in system.entities:
                    if entity.container_id != database.id:
                        continue
                    columns = [column['name'] for column in inspector.get_columns(entity.name)]
                    expected = [a.name for a in entity.attributes] + [
                        k.name for k in system.foreign_keys(entity)
                    ]
                    assert columns == expected, entity.name
                    foreign_keys = inspector.get_foreign_keys(entity.name)
                    assert [fk['constrained_columns'] for fk in foreign_keys] == [
                        [key.name] for key in system.foreign_keys(entity)
                    ]
                    assert all(fk['options'].get('ondelete') == 'RESTRICT' for fk in foreign_keys)
            finally:
                base.metadata.drop_all(engine)
                engine.dispose()


@pytest.mark.parametrize(
    'command',
    [('ruff', 'check', '--no-cache', '.'), ('ruff', 'format', '--check', '--no-cache', '.')],
)
def test_each_project_passes_ruff_with_its_own_configuration(generated, command):
    for project in sorted(path for path in generated.iterdir() if path.is_dir()):
        result = subprocess.run(
            [sys.executable, '-m', *command], cwd=project, capture_output=True, text=True, timeout=300
        )
        assert result.returncode == 0, (project.name, result.stdout + result.stderr)


def test_each_project_passes_ty(generated):
    for project in sorted(path for path in generated.iterdir() if path.is_dir()):
        result = subprocess.run(
            [sys.executable, '-m', 'ty', 'check', '--python', sys.prefix, '.'],
            cwd=project,
            capture_output=True,
            text=True,
            timeout=300,
        )
        assert result.returncode == 0, (project.name, result.stdout + result.stderr)
