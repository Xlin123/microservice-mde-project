"""The Docker Compose view of a system, for `out/compose.yaml`.

Each database container becomes a PostgreSQL service with a named volume and a
password secret. Each application becomes its service plus a one-shot migrate
service that creates its tables. All services share Compose's default network.

Example:
    view = compose_view(system)
    assert [service.name for service in view.databases] == ['order-database']
"""

import re
from dataclasses import dataclass
from urllib.parse import quote

from microservice_generator.errors import IRError
from microservice_generator.ir import ApplicationContainer, DatabaseContainer, System
from microservice_generator.naming import url_variable
from microservice_generator.syntax import package_name, project_name
from microservice_generator.views import GENERATED_SUFFIX

DATABASE_USER = 'app'
SECRETS_DIRECTORY = 'secrets'
_VOLUME_NAME = re.compile(r'[A-Za-z0-9][A-Za-z0-9_.-]*')


@dataclass(frozen=True)
class DatabaseService:
    """A PostgreSQL container. Its password is the secret `secret`."""

    name: str
    database: str
    host_port: int
    container_port: int
    volume: str
    secret: str


@dataclass(frozen=True)
class ApplicationService:
    """An application, built from its project, and the service migrating its tables.

    `environment` holds each database's password-less URL and password file.
    """

    name: str
    migrate_name: str
    project: str
    dockerfile: str
    migrate_module: str
    host_port: int
    container_port: int
    environment: tuple[tuple[str, str], ...]
    databases: tuple[str, ...]
    secrets: tuple[str, ...]


@dataclass(frozen=True)
class ComposeView:
    databases: tuple[DatabaseService, ...]
    applications: tuple[ApplicationService, ...]


def compose_view(system: System) -> ComposeView:
    """The Compose services for `system`. Raises `IRError` on unusable or colliding names."""
    databases = {database.id: _database_service(database) for database in system.databases}
    applications = tuple(
        _application_service(system, application, databases) for application in system.applications
    )
    _check_unique(
        'service name',
        [
            *(service.name for service in databases.values()),
            *(name for service in applications for name in (service.name, service.migrate_name)),
        ],
    )
    _check_unique('volume', [service.volume for service in databases.values()])
    return ComposeView(tuple(databases.values()), applications)


def _database_service(database: DatabaseContainer) -> DatabaseService:
    package = package_name(database.name)
    name = project_name(package) if package else None
    if name is None:
        raise IRError(f'containers.{database.id}', f'{database.name!r} cannot become a Compose service name')
    if not _VOLUME_NAME.fullmatch(database.volume):
        raise IRError(
            f'containers.{database.id}.volume',
            f'{database.volume!r} is not a Docker volume name; use letters, digits and _ . -',
        )
    return DatabaseService(
        name=name,
        database=database.database,
        host_port=database.ports.host,
        container_port=database.ports.container,
        volume=database.volume,
        secret=f'{name}-password',
    )


def _application_service(
    system: System, application: ApplicationContainer, databases: dict[str, DatabaseService]
) -> ApplicationService:
    project = project_name(application.package_name)
    if project is None:
        raise IRError(
            f'containers.{application.id}', f'{application.name!r} cannot become a Compose service name'
        )
    generated_package = f'{application.package_name}{GENERATED_SUFFIX}'
    own = [(database, databases[database.id]) for database in system.databases_of(application)]
    environment = []
    for database, service in own:
        variable = url_variable(database)
        url = (
            f'postgresql+psycopg://{DATABASE_USER}@{service.name}:{service.container_port}/'
            f'{quote(service.database, safe="")}'
        )
        environment.append((variable, url))
        environment.append(
            (f'{variable.removesuffix("_URL")}_PASSWORD_FILE', f'/run/secrets/{service.secret}')
        )
    return ApplicationService(
        name=project,
        migrate_name=f'{project}-migrate',
        project=project,
        dockerfile=f'{generated_package}/Dockerfile',
        migrate_module=f'{generated_package}.db.migrate',
        host_port=application.ports.host,
        container_port=application.ports.container,
        environment=tuple(environment),
        databases=tuple(service.name for _, service in own),
        secrets=tuple(service.secret for _, service in own),
    )


def _check_unique(kind: str, names: list[str]) -> None:
    seen = set()
    for name in names:
        if name in seen:
            raise IRError('containers', f'two containers would both use the Compose {kind} {name!r}')
        seen.add(name)
