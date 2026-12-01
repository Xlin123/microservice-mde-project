"""Decide which files to generate for a `System`, without touching the disk.

Each application becomes one project directory, named for its distribution
(`order-application`), holding the client package and the generated package:

    out/order-application/order_application/
    out/order-application/order_application_generated/

Example:
    for service in plan(system):
        print(service.project, service.generated_package, sorted(service.generated_files))
"""

from collections import Counter
from dataclasses import dataclass
from pathlib import PurePosixPath

from microservice_generator import compose, naming
from microservice_generator.errors import IRError
from microservice_generator.ir import ApplicationContainer, Entity, System
from microservice_generator.render import render, runtime_files
from microservice_generator.syntax import project_name
from microservice_generator.views import GENERATED_SUFFIX, ServiceView, service_view

MARKER_FILE = '.microservice-generator'
"""Present in every generated package; only directories holding it are ever replaced."""

GENERATED_TEMPLATES = (
    ('generated/__init__.py.j2', '__init__.py'),
    ('generated/MARKER.j2', MARKER_FILE),
    ('generated/schemas.py.j2', 'schemas.py'),
    ('generated/repositories.py.j2', 'repositories.py'),
    ('generated/services.py.j2', 'services.py'),
    ('generated/routers.py.j2', 'routers.py'),
    ('generated/app.py.j2', 'app.py'),
    ('generated/db/__init__.py.j2', 'db/__init__.py'),
    ('generated/db/models.py.j2', 'db/models.py'),
    ('generated/db/session.py.j2', 'db/session.py'),
    ('generated/db/migrate.py.j2', 'db/migrate.py'),
    ('generated/Dockerfile.j2', 'Dockerfile'),
    ('generated/Dockerfile.dockerignore.j2', 'Dockerfile.dockerignore'),
)
"""(template, path inside `<service>_generated/`) for every generated file."""

CLIENT_TEMPLATES = (
    ('client/__init__.py.j2', '__init__.py'),
    ('client/repositories.py.j2', 'repositories.py'),
    ('client/services.py.j2', 'services.py'),
    ('client/routers.py.j2', 'routers.py'),
    ('client/main.py.j2', 'main.py'),
)
"""(template, path inside `<service>/`) for every client file scaffolded once."""

PROJECT_TEMPLATES = (
    ('project/pyproject.toml.j2', 'pyproject.toml'),
    ('project/test_startup.py.j2', 'tests/test_startup.py'),
)
"""(template, path inside the project directory) for every project file scaffolded once."""


@dataclass(frozen=True)
class ServiceOutput:
    """Everything the generator writes for one application.

    `project` is the application's directory in the output directory, and `package`
    its client package. `generated_files` are relative to `generated_package`, which
    is replaced whole. `client_files` are relative to `project` and written only if
    missing.
    """

    project: str
    package: str
    generated_files: dict[PurePosixPath, str]
    client_files: dict[PurePosixPath, str]

    @property
    def generated_package(self) -> str:
        return f'{self.package}{GENERATED_SUFFIX}'


def plan(system: System) -> tuple[ServiceOutput, ...]:
    """The output for every application container.

    Database containers get no package of their own; their entities are generated
    inside each application that depends on them. Raises `IRError` if generated
    package or Python names would collide.
    """
    _check_package_names(system)
    return tuple(_service_output(system, application) for application in system.applications)


def plan_root_files(system: System) -> dict[PurePosixPath, str]:
    """Files generated directly in the output directory and replaced every run."""
    view = compose.compose_view(system)
    return {
        PurePosixPath('compose.yaml'): render(
            'root/compose.yaml.j2',
            compose=view,
            database_user=compose.DATABASE_USER,
            secrets_directory=compose.SECRETS_DIRECTORY,
        )
    }


def application_entities(system: System, application: ApplicationContainer) -> tuple[Entity, ...]:
    """Entities of the application's databases plus any entity its methods mention."""
    classes = (
        *system.routers_of(application),
        *system.services_of(application),
        *system.repositories_of(application),
    )
    referenced = {
        entity_id for owner in classes for method in owner.methods for entity_id in method.entity_ids()
    }
    own = set(application.database_ids)
    return tuple(
        entity for entity in system.entities if entity.container_id in own or entity.id in referenced
    )


def _check_package_names(system: System) -> None:
    for application in system.applications:
        _project(application)
    packages = [
        name
        for application in system.applications
        for name in (application.package_name, f'{application.package_name}{GENERATED_SUFFIX}')
    ]
    for name in sorted(name for name, count in Counter(packages).items() if count > 1):
        raise IRError('containers', f'two applications would both generate the package {name!r}')


def _service_output(system: System, application: ApplicationContainer) -> ServiceOutput:
    entities = application_entities(system, application)
    naming.check_application(system, application, entities)
    service = service_view(system, application, entities)
    project = _project(application)
    generated = {
        PurePosixPath(path): render(template, service=service, project=project)
        for template, path in GENERATED_TEMPLATES
    }
    for path, source in runtime_files().items():
        generated[PurePosixPath('runtime') / path] = source
    client = {
        PurePosixPath(service.package) / path: _render(template, service)
        for template, path in CLIENT_TEMPLATES
    }
    for template, path in PROJECT_TEMPLATES:
        client[PurePosixPath(path)] = render(
            template, service=service, project=project, generated_package=service.generated_package
        )
    return ServiceOutput(project, service.package, generated, client)


def _project(application: ApplicationContainer) -> str:
    """The application's project directory name, or an `IRError` if it has none."""
    project = project_name(application.package_name)
    if project is None:
        raise IRError(
            f'containers.{application.id}',
            f'package {application.package_name!r} cannot become a project directory; '
            'it must start and end with a letter or digit',
        )
    return project


def _render(template: str, service: ServiceView) -> str:
    return render(template, service=service)
