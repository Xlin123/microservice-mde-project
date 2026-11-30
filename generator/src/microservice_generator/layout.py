"""Decide which files to generate for a `System`, without touching the disk.

Example:
    files = project_files(system)
    print(sorted(str(path) for path in files))
"""

from pathlib import PurePosixPath

from microservice_generator import naming
from microservice_generator.emit.app import errors_module, main_module
from microservice_generator.emit.database import session_module
from microservice_generator.emit.models import models_module
from microservice_generator.emit.routers import router_module
from microservice_generator.emit.schemas import schemas_module
from microservice_generator.emit.source import GENERATED_HEADER
from microservice_generator.ir import ApplicationContainer, Entity, System

SUBPACKAGES = ('app', 'routers', 'schemas', 'services', 'repositories', 'db')


def project_files(system: System) -> dict[PurePosixPath, str]:
    """Map each output path, relative to the output directory, to its contents.

    One package is generated per application container. Database containers get no
    package of their own; their entities are generated inside each application that
    depends on them. Raises `IRError` if generated Python names would collide.
    """
    files: dict[PurePosixPath, str] = {}
    for application in system.applications:
        files.update(_application_files(system, application))
    return files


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


def _application_files(system: System, application: ApplicationContainer) -> dict[PurePosixPath, str]:
    entities = application_entities(system, application)
    naming.check_application(system, application, entities)
    routers = system.routers_of(application)
    package = application.package_name
    schema_names = {entity.id: f'schemas.{naming.schema_name(entity)}' for entity in entities}

    root = PurePosixPath(package)
    files = {root / '__init__.py': f'{GENERATED_HEADER}"""The {application.name} service."""\n'}
    for subpackage in SUBPACKAGES:
        files[root / subpackage / '__init__.py'] = GENERATED_HEADER
    databases = system.databases_of(application)
    files[root / 'app' / 'main.py'] = main_module(application, routers, databases)
    files[root / 'db' / 'models.py'] = models_module(system, databases)
    files[root / 'db' / 'session.py'] = session_module(databases)
    files[root / 'app' / 'errors.py'] = errors_module()
    files[root / 'schemas' / 'entities.py'] = schemas_module(system, entities)
    for router in routers:
        files[root / 'routers' / f'{naming.snake_case(router.name)}.py'] = router_module(
            router, package, schema_names
        )
    return files
