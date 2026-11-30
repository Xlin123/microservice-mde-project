"""Cross-element rules over a structurally valid `System`.

EVL already checks the UML model, but the IR is a separate file that may be edited
or produced by a faulty transformation, so the rules the generator relies on are
checked again here. Each failure names its CON-xx rule from documentation/mappings.md.

Example:
    rules.check(system)  # raises IRError on the first violation
"""

from collections import Counter

from microservice_generator.errors import IRError
from microservice_generator.ir import (
    Entity,
    EntityRef,
    Method,
    Multiplicity,
    Primitive,
    Repository,
    Router,
    Service,
    System,
)
from microservice_generator.syntax import path_parameters, route_pattern


def check(system: System) -> None:
    """Raise `IRError` for the first rule `system` violates."""
    _check_ids(system)
    _check_containers(system)
    _check_class_ownership(system)
    _check_names(system)
    _check_class_dependencies(system)
    _check_method_types(system)
    _check_calls(system)
    _check_routes(system)
    _check_router_scopes(system)
    _check_entities(system)


def _class_location(class_id: str) -> str:
    return f'classes.{class_id}'


def _method_location(class_id: str, method_id: str) -> str:
    return f'classes.{class_id}.methods.{method_id}'


def _duplicates(values) -> list:
    return [value for value, count in Counter(values).items() if count > 1]


def _check_ids(system: System) -> None:
    container_ids = [c.id for c in system.applications] + [c.id for c in system.databases]
    class_ids = [c.id for c in (*system.routers, *system.services, *system.repositories, *system.entities)]
    method_ids = [m.id for c in (*system.routers, *system.services, *system.repositories) for m in c.methods]
    duplicates = _duplicates(container_ids + class_ids + method_ids)
    if duplicates:
        raise IRError('<document>', f'ids must be globally unique; repeated: {sorted(duplicates)}')
    primitive_names = {primitive.value for primitive in Primitive}
    for entity in system.entities:
        if entity.id in primitive_names:
            raise IRError(_class_location(entity.id), 'an entity id must not be a primitive type name')


def _check_containers(system: System) -> None:
    database_ids = {database.id for database in system.databases}
    for application in system.applications:
        for database_id in application.database_ids:
            if database_id not in database_ids:
                raise IRError(
                    f'containers.{application.id}.depends_on',
                    f'{database_id!r} is not a database container (REL-09)',
                )
    containers = (*system.applications, *system.databases)
    for port in _duplicates(container.ports.host for container in containers):
        raise IRError('containers', f'host port {port} is used by more than one container (CON-14)')
    for package in _duplicates(application.package_name for application in system.applications):
        raise IRError('containers', f'more than one application maps to the package {package!r}')


def _check_class_ownership(system: System) -> None:
    application_ids = {application.id for application in system.applications}
    database_ids = {database.id for database in system.databases}
    for owned in (*system.routers, *system.services, *system.repositories):
        if owned.container_id not in application_ids:
            raise IRError(
                f'{_class_location(owned.id)}.container',
                f'{owned.container_id!r} is not an application container (CON-01, CON-09)',
            )
    for entity in system.entities:
        if entity.container_id not in database_ids:
            raise IRError(
                f'{_class_location(entity.id)}.container',
                f'{entity.container_id!r} is not a database container (CON-10)',
            )


def _check_names(system: System) -> None:
    containers = (*system.applications, *system.databases)
    for name in _duplicates(container.name for container in containers):
        raise IRError('containers', f'container name {name!r} is used more than once (CON-31)')
    classes = (*system.routers, *system.services, *system.repositories, *system.entities)
    for container in containers:
        for name in _duplicates(c.name for c in classes if c.container_id == container.id):
            raise IRError(
                'classes', f'class name {name!r} is used more than once in {container.id!r} (CON-31)'
            )
    for owner in (*system.routers, *system.services, *system.repositories):
        for name in _duplicates(method.name for method in owner.methods):
            raise IRError(_class_location(owner.id), f'method name {name!r} is used more than once (CON-31)')


def _check_class_dependencies(system: System) -> None:
    router_targets = {c.id for c in (*system.services, *system.repositories)}
    entity_ids = {entity.id for entity in system.entities}
    for owner in (*system.routers, *system.services):
        for target in owner.depends_on:
            if target not in router_targets:
                raise IRError(
                    f'{_class_location(owner.id)}.depends_on',
                    f'{target!r} is not a service or repository (CON-17)',
                )
            if target == owner.id:
                raise IRError(f'{_class_location(owner.id)}.depends_on', 'a class must not depend on itself')
    for repository in system.repositories:
        for target in repository.depends_on:
            if target not in entity_ids:
                raise IRError(
                    f'{_class_location(repository.id)}.depends_on', f'{target!r} is not an entity (CON-17)'
                )
    applications = {application.id: application for application in system.applications}
    entities = {entity.id: entity for entity in system.entities}
    for repository in system.repositories:
        application = applications[repository.container_id]
        for entity_id in repository.depends_on:
            if entities[entity_id].container_id not in application.database_ids:
                raise IRError(
                    f'{_class_location(repository.id)}.depends_on',
                    f'{application.id!r} must depend on the database owning {entity_id!r} (CON-28)',
                )


def _check_method_types(system: System) -> None:
    entity_ids = {entity.id for entity in system.entities}
    for owner in (*system.routers, *system.services, *system.repositories):
        for method in owner.methods:
            location = _method_location(owner.id, method.id)
            types = [(f'parameters.{p.name}', p.type) for p in method.parameters]
            if method.returns:
                types.append(('returns', method.returns.type))
            for where, type_ref in types:
                if isinstance(type_ref, EntityRef) and type_ref.entity_id not in entity_ids:
                    raise IRError(
                        f'{location}.{where}.type',
                        f'{type_ref.entity_id!r} is neither a primitive type nor an entity id (CON-49)',
                    )


def _check_calls(system: System) -> None:
    callee_owner = {
        method.id: owner for owner in (*system.services, *system.repositories) for method in owner.methods
    }
    for repository in system.repositories:
        for method in repository.methods:
            if method.calls:
                raise IRError(
                    f'{_method_location(repository.id, method.id)}.calls',
                    'repository methods must not call other methods (CON-54)',
                )
    for caller in (*system.routers, *system.services):
        called_classes = set()
        for method in caller.methods:
            for callee_id in method.calls:
                location = f'{_method_location(caller.id, method.id)}.calls'
                callee = callee_owner.get(callee_id)
                if callee is None:
                    raise IRError(location, f'{callee_id!r} is not a service or repository method (CON-55)')
                if callee.id == caller.id:
                    continue
                if callee.id not in caller.depends_on:
                    raise IRError(location, f'{caller.id!r} must depend on {callee.id!r} to call it (CON-23)')
                called_classes.add(callee.id)
        for target in caller.depends_on:
            if target not in called_classes:
                raise IRError(
                    f'{_class_location(caller.id)}.depends_on',
                    f'no method of {caller.id!r} calls a method of {target!r} (CON-22)',
                )


def _check_routes(system: System) -> None:
    for application in system.applications:
        seen = {}
        for router in system.routers_of(application):
            for method in router.methods:
                location = _method_location(router.id, method.id)
                _check_path_parameters(method, location)
                key = (method.http.method, route_pattern(router.prefix, method.http.path))
                if key in seen:
                    raise IRError(
                        location,
                        f'{key[0].value} {router.prefix}{method.http.path} duplicates {seen[key]} (CON-29)',
                    )
                seen[key] = location


def _check_path_parameters(method: Method, location: str) -> None:
    parameters = {parameter.name: parameter for parameter in method.parameters}
    for name in path_parameters(method.http.path):
        parameter = parameters.get(name)
        if parameter is None:
            raise IRError(f'{location}.http.path', f'path parameter {name!r} has no matching input (CON-08)')
        if not isinstance(parameter.type, Primitive) or parameter.multiplicity is not Multiplicity.ONE:
            raise IRError(
                f'{location}.parameters.{name}',
                'a path parameter must be a required primitive (CON-38)',
            )


def _router_scope(router: Router, services: dict[str, Service]) -> set[str]:
    """Ids of every service and repository reachable from `router` through class dependencies."""
    scope, pending = set(), list(router.depends_on)
    while pending:
        class_id = pending.pop()
        if class_id in scope:
            continue
        scope.add(class_id)
        if class_id in services:
            pending.extend(services[class_id].depends_on)
    return scope


def _check_router_scopes(system: System) -> None:
    services = {service.id: service for service in system.services}
    repositories: dict[str, Repository] = {repository.id: repository for repository in system.repositories}
    owners = {c.id: c.container_id for c in (*system.services, *system.repositories)}
    claimed_by = {}
    for router in system.routers:
        location = _class_location(router.id)
        scope = _router_scope(router, services)
        reached = sorted(class_id for class_id in scope if class_id in repositories)
        if len(reached) != 1:
            raise IRError(location, f'must reach exactly one repository, reaches {reached} (CON-24)')
        for class_id in sorted(scope):
            if owners[class_id] != router.container_id:
                raise IRError(location, f'{class_id!r} belongs to another application (CON-27)')
            if class_id in claimed_by:
                raise IRError(
                    location,
                    f'{class_id!r} is already used by router {claimed_by[class_id]!r} (CON-25, CON-26)',
                )
            claimed_by[class_id] = router.id


def _check_entities(system: System) -> None:
    entities = {entity.id: entity for entity in system.entities}
    properties: dict[str, list[str]] = {
        entity.id: [a.name for a in entity.attributes] for entity in system.entities
    }
    for entity in system.entities:
        _check_primary_key(entity)
    for entity in system.entities:
        foreign_keys = []
        for association in entity.associations:
            location = f'{_class_location(entity.id)}.associations.{association.id}'
            target = entities.get(association.target_id)
            if target is None:
                raise IRError(f'{location}.target', f'{association.target_id!r} is not an entity (CON-18)')
            if target.container_id != entity.container_id:
                raise IRError(f'{location}.target', 'associated entities must share a database (CON-43)')
            properties[entity.id].append(association.role)
            properties[target.id].append(association.inverse_role)
            foreign_keys.append(f'{association.role}_{target.primary_key.name}')
        columns = [attribute.name for attribute in entity.attributes] + foreign_keys
        for column in _duplicates(columns):
            raise IRError(
                _class_location(entity.id),
                f'generated column {column!r} collides with another column (CON-45)',
            )
    for entity_id, names in properties.items():
        for name in _duplicates(names):
            raise IRError(
                _class_location(entity_id), f'property or role {name!r} is defined more than once (CON-44)'
            )


def _check_primary_key(entity: Entity) -> None:
    location = f'{_class_location(entity.id)}.attributes'
    keys = [attribute for attribute in entity.attributes if attribute.is_primary_key]
    if len(keys) != 1:
        raise IRError(location, f'must have exactly one primary key, has {len(keys)} (CON-11)')
    key = keys[0]
    if key.multiplicity is not Multiplicity.ONE:
        raise IRError(f'{location}.{key.name}', 'the primary key must be required (CON-40)')
    if key.type not in (Primitive.INTEGER, Primitive.STRING):
        raise IRError(f'{location}.{key.name}', 'the primary key must be Integer or String (CON-41)')
