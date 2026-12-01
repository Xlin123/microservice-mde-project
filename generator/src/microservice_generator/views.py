"""Plain, template-ready views of the validated IR.

Templates read only these objects. Every naming, typing and ordering decision is
made here in Python, where it is tested; templates only lay the code out.

Example:
    service = service_view(system, application, entities)
    assert service.generated_package == 'order_service_generated'
"""

from dataclasses import dataclass

from microservice_generator.errors import IRError
from microservice_generator.ir import (
    ApplicationContainer,
    DatabaseContainer,
    Entity,
    EntityRef,
    Method,
    Multiplicity,
    Primitive,
    Repository,
    Router,
    Service,
    System,
    TypeRef,
)
from microservice_generator.naming import (
    base_class_name,
    engine_function,
    repository_databases,
    schema_name,
    snake_case,
    url_variable,
)

GENERATED_SUFFIX = '_generated'
IMPLEMENTATION_SUFFIX = 'Impl'

PYTHON_TYPES = {
    Primitive.STRING: 'str',
    Primitive.INTEGER: 'int',
    Primitive.BOOLEAN: 'bool',
    Primitive.REAL: 'float',
}

SQL_TYPES = {
    Primitive.STRING: 'sqlalchemy.Text',
    Primitive.INTEGER: 'sqlalchemy.BigInteger',
    Primitive.BOOLEAN: 'sqlalchemy.Boolean',
    Primitive.REAL: 'sqlalchemy.Double',
}
"""SQLAlchemy types rendering as TEXT, BIGINT, BOOLEAN and DOUBLE PRECISION (mappings.md 4.6)."""

ENGINE_MODULE = 'sqlalchemy'
"""`DependencyView.module` of an engine dependency; not a generated module."""


@dataclass(frozen=True)
class FieldView:
    """A typed name: a schema field or a method parameter. `optional` means `= None`."""

    name: str
    annotation: str
    optional: bool

    @property
    def declaration(self) -> str:
        """`name: annotation`, with ` = None` when optional."""
        return f'{self.name}: {self.annotation}{" = None" if self.optional else ""}'


@dataclass(frozen=True)
class SchemaView:
    """One entity's Pydantic schema."""

    name: str
    fields: tuple[FieldView, ...]


@dataclass(frozen=True)
class MethodView:
    """A method signature. `operation` is the model name, e.g. `OrderService.createOrder`.

    `uses_schemas` is true when a parameter or the return is an entity schema.
    """

    name: str
    operation: str
    parameters: tuple[FieldView, ...]
    returns: str
    uses_schemas: bool

    def parameter_list(self, with_self: bool) -> tuple[str, ...]:
        """The entries between the parentheses: `self`, `*`, then each declaration."""
        head = ('self',) if with_self else ()
        if not self.parameters:
            return head
        return (*head, '*', *(parameter.declaration for parameter in self.parameters))

    def forwarded_arguments(self) -> tuple[str, ...]:
        """Keyword arguments passing every parameter on: `name=name`."""
        return tuple(f'{parameter.name}={parameter.name}' for parameter in self.parameters)


@dataclass(frozen=True)
class RouteView:
    """A router method with its HTTP binding.

    `returns` is the type the registered route declares, which drops `None` from a
    0..1 result: a None result answers 404 instead of a null body.
    """

    method: MethodView
    http_method: str
    path: str
    status_code: int | None
    returns: str
    should_answer_404_on_none: bool

    def decorator_arguments(self) -> tuple[str, ...]:
        """Arguments of the `@router.<method>(...)` decorator registering this route."""
        arguments = [repr(self.path)]
        if self.status_code is not None:
            arguments.append(f'status_code={self.status_code}')
        if self.should_answer_404_on_none:
            arguments.append("responses={404: {'description': 'Not Found'}}")
        return tuple(arguments)

    def found_or_404_arguments(self) -> tuple[str, ...]:
        """Arguments of `errors.found_or_404(...)`: the implementation's method, then its arguments."""
        return (f'implementation.{self.method.name}', *self.method.forwarded_arguments())


@dataclass(frozen=True)
class DependencyView:
    """A constructor dependency: attribute `name`, typed by `module.class_name`."""

    name: str
    module: str
    class_name: str


@dataclass(frozen=True)
class ClassView:
    """A router, service or repository.

    `attribute` is its snake_case name, used for constructor parameters and variables.
    """

    name: str
    implementation: str
    attribute: str
    dependencies: tuple[DependencyView, ...]
    methods: tuple[MethodView, ...]

    def dependency_arguments(self) -> tuple[str, ...]:
        """Keyword arguments passing each dependency by its variable: `name=name`."""
        return tuple(f'{dependency.name}={dependency.name}' for dependency in self.dependencies)


@dataclass(frozen=True)
class RouterView:
    """A router: its class, prefix, and routes in registration order."""

    cls: ClassView
    prefix: str
    routes: tuple[RouteView, ...]
    builder: str


@dataclass(frozen=True)
class ColumnView:
    """A mapped column. `foreign_key` is the referenced `Table.column`, if any."""

    name: str
    python_type: str
    sql_type: str
    primary_key: bool
    nullable: bool
    foreign_key: str | None


@dataclass(frozen=True)
class RelationshipView:
    """A relationship attribute.

    `foreign_keys` is a Python expression naming the column; `remote_side` is set for
    the reference end of a self-reference.
    """

    name: str
    annotation: str
    back_populates: str
    foreign_keys: str
    remote_side: str | None


@dataclass(frozen=True)
class ModelView:
    """One entity's SQLAlchemy model; the table is named exactly like the entity."""

    class_name: str
    table_name: str
    columns: tuple[ColumnView, ...]
    relationships: tuple[RelationshipView, ...]


@dataclass(frozen=True)
class DatabaseView:
    """One database the application uses, with its declarative base and models."""

    name: str
    base_class: str
    engine_function: str
    url_variable: str
    models: tuple[ModelView, ...]


@dataclass(frozen=True)
class ServiceView:
    """One application container as the templates see it.

    `container_port` is the port the service listens on inside its container (MAP-01).
    """

    name: str
    package: str
    generated_package: str
    container_port: int
    schemas: tuple[SchemaView, ...]
    databases: tuple[DatabaseView, ...]
    repositories: tuple[ClassView, ...]
    services: tuple[ClassView, ...]
    routers: tuple[RouterView, ...]

    def imports(self, classes: tuple[ClassView, ...], own_module: str | None = None) -> tuple[str, ...]:
        """Generated modules that code for `classes` refers to, sorted.

        `schemas` when a signature uses an entity, plus the module of each
        dependency other than `own_module`.
        """
        modules = {dependency.module for cls in classes for dependency in cls.dependencies}
        if self.uses_schemas(classes):
            modules.add('schemas')
        modules -= {own_module, ENGINE_MODULE}
        return tuple(sorted(modules))

    def uses_engines(self, classes: tuple[ClassView, ...]) -> bool:
        return any(dependency.module == ENGINE_MODULE for cls in classes for dependency in cls.dependencies)

    def uses_schemas(self, classes: tuple[ClassView, ...]) -> bool:
        return any(method.uses_schemas for cls in classes for method in cls.methods)

    def router_arguments(self) -> tuple[str, ...]:
        """Keyword arguments passing each router implementation to `create_app`."""
        return tuple(f'{router.cls.attribute}={router.cls.attribute}' for router in self.routers)

    @property
    def router_classes(self) -> tuple[ClassView, ...]:
        return tuple(router.cls for router in self.routers)

    @property
    def has_optional_route_results(self) -> bool:
        """Whether a route answers 404 on None, so routers.py needs the runtime's errors."""
        return any(route.should_answer_404_on_none for router in self.routers for route in router.routes)


def registration_key(method: Method) -> tuple[int, ...]:
    """Sort key placing fixed segments before placeholders at the first difference.

    Starlette tries routes in registration order, so `/latest` must come before
    `/{order_id}` or it would be captured as an id.
    """
    segments = [segment for segment in method.http.path.split('/') if segment]
    return tuple(1 if segment.startswith('{') else 0 for segment in segments)


def service_view(
    system: System, application: ApplicationContainer, entities: tuple[Entity, ...]
) -> ServiceView:
    schema_names = {entity.id: f'schemas.{schema_name(entity)}' for entity in entities}
    modules = {
        **{service.id: ('services', service) for service in system.services_of(application)},
        **{repository.id: ('repositories', repository) for repository in system.repositories_of(application)},
    }

    def class_view(owner: Router | Service | Repository) -> ClassView:
        dependencies = tuple(
            DependencyView(snake_case(modules[target][1].name), modules[target][0], modules[target][1].name)
            for target in owner.depends_on
            if target in modules
        )
        if isinstance(owner, Repository):
            dependencies += tuple(
                DependencyView(engine_function(database), ENGINE_MODULE, 'Engine')
                for database in repository_databases(system, owner)
            )
        return ClassView(
            name=owner.name,
            implementation=f'{owner.name}{IMPLEMENTATION_SUFFIX}',
            attribute=snake_case(owner.name),
            dependencies=dependencies,
            methods=tuple(_method_view(owner, method, schema_names) for method in owner.methods),
        )

    return ServiceView(
        name=application.name,
        package=application.package_name,
        generated_package=f'{application.package_name}{GENERATED_SUFFIX}',
        container_port=application.ports.container,
        schemas=tuple(_schema_view(system, entity) for entity in entities),
        databases=tuple(_database_view(system, database) for database in system.databases_of(application)),
        repositories=tuple(class_view(repository) for repository in system.repositories_of(application)),
        services=tuple(
            class_view(service) for service in _construction_order(system.services_of(application))
        ),
        routers=tuple(
            _router_view(router, class_view(router), schema_names)
            for router in system.routers_of(application)
        ),
    )


def _python_type(type_ref: TypeRef, multiplicity: Multiplicity, schema_names: dict[str, str]) -> str:
    element = schema_names[type_ref.entity_id] if isinstance(type_ref, EntityRef) else PYTHON_TYPES[type_ref]
    match multiplicity:
        case Multiplicity.ONE:
            return element
        case Multiplicity.OPTIONAL:
            return f'{element} | None'
        case Multiplicity.MANY:
            return f'list[{element}]'


def _schema_view(system: System, entity: Entity) -> SchemaView:
    fields = [
        FieldView(a.name, _python_type(a.type, a.multiplicity, {}), a.multiplicity is Multiplicity.OPTIONAL)
        for a in entity.attributes
    ]
    fields += [
        FieldView(k.name, _python_type(k.type, k.multiplicity, {}), k.multiplicity is Multiplicity.OPTIONAL)
        for k in system.foreign_keys(entity)
    ]
    return SchemaView(schema_name(entity), tuple(fields))


def _method_view(
    owner: Router | Service | Repository, method: Method, schema_names: dict[str, str]
) -> MethodView:
    parameters = tuple(
        FieldView(
            p.name,
            _python_type(p.type, p.multiplicity, schema_names),
            p.multiplicity is Multiplicity.OPTIONAL,
        )
        for p in method.parameters
    )
    returns = (
        'None'
        if method.returns is None
        else _python_type(method.returns.type, method.returns.multiplicity, schema_names)
    )
    return MethodView(
        snake_case(method.name), f'{owner.name}.{method.name}', parameters, returns, bool(method.entity_ids())
    )


def _router_view(router: Router, cls: ClassView, schema_names: dict[str, str]) -> RouterView:
    views = {method.id: view for method, view in zip(router.methods, cls.methods, strict=True)}
    routes = tuple(
        _route_view(method, views[method.id], schema_names)
        for method in sorted(router.methods, key=registration_key)
    )
    return RouterView(cls, router.prefix, routes, f'build_{cls.attribute}')


def _route_view(method: Method, view: MethodView, schema_names: dict[str, str]) -> RouteView:
    returns = method.returns
    is_optional_result = returns is not None and returns.multiplicity is Multiplicity.OPTIONAL
    route_returns = view.returns
    if is_optional_result:
        route_returns = _python_type(returns.type, Multiplicity.ONE, schema_names)
    return RouteView(
        method=view,
        http_method=method.http.method.value.lower(),
        path=method.http.path,
        status_code=204 if returns is None else None,
        returns=route_returns,
        should_answer_404_on_none=is_optional_result,
    )


def _construction_order(services: tuple[Service, ...]) -> tuple[Service, ...]:
    """Services ordered so each comes after the services it depends on.

    Constructor injection cannot build a cycle, so cyclic service dependencies are
    an error.
    """
    by_id = {service.id: service for service in services}
    ordered: list[Service] = []
    visiting: set[str] = set()

    def visit(service: Service, path: tuple[str, ...]) -> None:
        if service in ordered:
            return
        if service.id in visiting:
            cycle = ' -> '.join((*path, service.id))
            raise IRError(f'classes.{service.id}.depends_on', f'service dependencies form a cycle: {cycle}')
        visiting.add(service.id)
        for target in service.depends_on:
            if target in by_id:
                visit(by_id[target], (*path, service.id))
        visiting.discard(service.id)
        ordered.append(service)

    for service in services:
        visit(service, ())
    return tuple(ordered)


def _database_view(system: System, database: DatabaseContainer) -> DatabaseView:
    entities = tuple(entity for entity in system.entities if entity.container_id == database.id)
    return DatabaseView(
        name=database.name,
        base_class=base_class_name(database),
        engine_function=engine_function(database),
        url_variable=url_variable(database),
        models=tuple(_model_view(system, entity) for entity in entities),
    )


def _optional(python_type: str, multiplicity: Multiplicity) -> str:
    return f'{python_type} | None' if multiplicity is Multiplicity.OPTIONAL else python_type


def _model_view(system: System, entity: Entity) -> ModelView:
    columns = [
        ColumnView(
            name=attribute.name,
            python_type=_optional(PYTHON_TYPES[attribute.type], attribute.multiplicity),
            sql_type=SQL_TYPES[attribute.type],
            primary_key=attribute.is_primary_key,
            nullable=attribute.multiplicity is Multiplicity.OPTIONAL,
            foreign_key=None,
        )
        for attribute in entity.attributes
    ]
    relationships = []
    for key in system.foreign_keys(entity):
        association = key.association
        target = system.entity(association.target_id)
        columns.append(
            ColumnView(
                name=key.name,
                python_type=_optional(PYTHON_TYPES[key.type], key.multiplicity),
                sql_type=SQL_TYPES[key.type],
                primary_key=False,
                nullable=key.multiplicity is Multiplicity.OPTIONAL,
                foreign_key=f'{target.name}.{target.primary_key.name}',
            )
        )
        relationships.append(
            RelationshipView(
                name=association.role,
                annotation=f'orm.Mapped[{_optional(target.name, key.multiplicity)!r}]',
                back_populates=association.inverse_role,
                foreign_keys=f'[{key.name}]',
                # A self-reference needs the referenced side named explicitly.
                remote_side=entity.primary_key.name if target.id == entity.id else None,
            )
        )
    for owner, association in system.inverse_associations(entity):
        key = next(key for key in system.foreign_keys(owner) if key.association == association)
        relationships.append(
            RelationshipView(
                name=association.inverse_role,
                annotation=f'orm.Mapped[list[{owner.name!r}]]',
                back_populates=association.role,
                foreign_keys=repr(f'{owner.name}.{key.name}'),
                remote_side=None,
            )
        )
    return ModelView(entity.name, entity.name, tuple(columns), tuple(relationships))
