"""Python names for generated modules, functions and fields.

Model names are camelCase or PascalCase; generated modules and functions use
snake_case. Every derived name is checked for collisions before any code is
emitted, so two model names can never silently become one Python name.

Example:
    assert snake_case('getOrder') == 'get_order'
    assert snake_case('HTTPServer') == 'http_server'
"""

import re
from collections import Counter

from microservice_generator.errors import IRError
from microservice_generator.ir import ApplicationContainer, DatabaseContainer, Entity, Repository, System
from microservice_generator.syntax import is_python_identifier, package_name

_WORD_BOUNDARY = re.compile(r'(?<=[a-z0-9])(?=[A-Z])|(?<=[A-Z])(?=[A-Z][a-z])')

GENERATED_NAMES = frozenset(
    {
        'abc',
        'annotations',
        'app',
        'create_app',
        'errors',
        'fastapi',
        'implementation',
        'pydantic',
        'repositories',
        'router',
        'routers',
        'schemas',
        'self',
        'services',
        'session',
        'sqlalchemy',
        'orm',
    }
)
"""Names generated modules, builders and constructors use themselves.

No model class, method or parameter may become one of these, or it would shadow
an import, a module, or a local in generated code.
"""

PYDANTIC_RESERVED = frozenset(
    {
        'construct',
        'copy',
        'dict',
        'fields',
        'from_orm',
        'json',
        'parse_file',
        'parse_obj',
        'parse_raw',
        'schema',
        'schema_json',
        'update_forward_refs',
        'validate',
    }
)
"""Public `pydantic.BaseModel` attributes, besides the `model_` prefix, that a field must not shadow."""

SQLALCHEMY_RESERVED = frozenset({'metadata', 'registry', 'type_annotation_map'})
"""Public `orm.DeclarativeBase` attributes that a column or relationship must not shadow."""

POSTGRES_IDENTIFIER_MAX_BYTES = 63
"""PostgreSQL silently truncates longer identifiers, which could merge two names."""


def snake_case(name: str) -> str:
    """Split camelCase and PascalCase words with `_` and lower-case the result."""
    return _WORD_BOUNDARY.sub('_', name).lower()


def schema_name(entity: Entity) -> str:
    """The Pydantic schema class for an entity, e.g. `OrderSchema`."""
    return f'{entity.name}Schema'


def database_package(database: DatabaseContainer) -> str:
    """Snake-case name for a database container checked by `check_application`, e.g. `orders_db`."""
    name = package_name(database.name)
    assert name is not None, 'check_application rejects unusable database names'
    return name


def base_class_name(database: DatabaseContainer) -> str:
    """The declarative base of a database's tables, e.g. `OrdersDbBase`."""
    return ''.join(part.capitalize() for part in database_package(database).split('_')) + 'Base'


def engine_function(database: DatabaseContainer) -> str:
    """The function creating a database's engine, and the engine's variable, e.g. `orders_db_engine`."""
    return f'{database_package(database)}_engine'


def url_variable(database: DatabaseContainer) -> str:
    """The environment variable holding a database's URL, e.g. `ORDERS_DB_URL`."""
    return f'{database_package(database).upper()}_URL'


def repository_databases(system: System, repository: Repository) -> tuple[DatabaseContainer, ...]:
    """The databases owning the entities `repository` depends on, in container order."""
    database_ids = {system.entity(entity_id).container_id for entity_id in repository.depends_on}
    return tuple(database for database in system.databases if database.id in database_ids)


def _require_unique(names: list[str], location: str, what: str) -> None:
    for name in sorted(name for name, count in Counter(names).items() if count > 1):
        raise IRError(location, f'more than one {what} maps to the Python name {name!r}')


def _require_identifier(name: str, location: str, source: str) -> None:
    if not is_python_identifier(name):
        raise IRError(location, f'{source!r} becomes {name!r}, which is not a usable Python identifier')


def _require_free(name: str, location: str) -> None:
    if name in GENERATED_NAMES:
        raise IRError(location, f'{name!r} is reserved in generated code')


def check_application(
    system: System, application: ApplicationContainer, entities: tuple[Entity, ...]
) -> None:
    """Raise `IRError` if the generated Python names for `application` would collide."""
    _check_databases(system, application)
    engines = [engine_function(database) for database in system.databases_of(application)]
    classes = (
        *system.routers_of(application),
        *system.services_of(application),
        *system.repositories_of(application),
    )
    by_id = {owner.id: owner for owner in classes}
    for owner in classes:
        location = f'classes.{owner.id}'
        _require_free(owner.name, f'{location}.name')
        attribute = snake_case(owner.name)
        _require_identifier(attribute, f'{location}.name', owner.name)
        _require_free(attribute, f'{location}.name')
        dependencies = {snake_case(by_id[target].name) for target in owner.depends_on if target in by_id}
        if isinstance(owner, Repository):
            dependencies |= {engine_function(database) for database in repository_databases(system, owner)}
        for method in owner.methods:
            method_location = f'{location}.methods.{method.id}'
            function = snake_case(method.name)
            _require_identifier(function, f'{method_location}.name', method.name)
            _require_free(function, f'{method_location}.name')
            if function in dependencies:
                raise IRError(
                    f'{method_location}.name', f'{function!r} is also the attribute holding a dependency'
                )
            for parameter in method.parameters:
                _require_free(parameter.name, f'{method_location}.parameters.{parameter.name}')
        _require_unique([snake_case(method.name) for method in owner.methods], location, 'method')
    _require_unique(
        [snake_case(owner.name) for owner in classes] + engines,
        f'containers.{application.id}',
        'class or engine',
    )
    _require_unique([schema_name(entity) for entity in entities], f'containers.{application.id}', 'entity')
    for entity in entities:
        fields = [attribute.name for attribute in entity.attributes]
        fields += [key.name for key in system.foreign_keys(entity)]
        for field in fields:
            if field.startswith('model_') or field in PYDANTIC_RESERVED:
                raise IRError(
                    f'classes.{entity.id}', f'column {field!r} would shadow a pydantic.BaseModel attribute'
                )


def _check_databases(system: System, application: ApplicationContainer) -> None:
    databases = system.databases_of(application)
    for database in databases:
        if package_name(database.name) is None:
            raise IRError(
                f'containers.{database.id}.name',
                f'{database.name!r} cannot name generated code; use letters, digits, "_" and "-"',
            )
    _require_unique(
        [url_variable(database) for database in databases], f'containers.{application.id}', 'database'
    )
    reserved_classes = GENERATED_NAMES | {base_class_name(database) for database in databases}
    for entity in system.entities_of(application):
        location = f'classes.{entity.id}'
        if entity.name in reserved_classes:
            raise IRError(f'{location}.name', f'{entity.name!r} is reserved in the generated db/models.py')
        columns = [attribute.name for attribute in entity.attributes]
        columns += [key.name for key in system.foreign_keys(entity)]
        for identifier in (entity.name, *columns):
            if len(identifier.encode('utf-8')) > POSTGRES_IDENTIFIER_MAX_BYTES:
                raise IRError(
                    location,
                    f"{identifier!r} is longer than PostgreSQL's {POSTGRES_IDENTIFIER_MAX_BYTES}-byte limit",
                )
        properties = columns + [association.role for association in entity.associations]
        properties += [association.inverse_role for _, association in system.inverse_associations(entity)]
        _require_unique(properties, location, 'column or relationship')
        for name in properties:
            if name in SQLALCHEMY_RESERVED:
                raise IRError(location, f'{name!r} would shadow an orm.DeclarativeBase attribute')
