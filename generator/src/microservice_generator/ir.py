"""Validated, immutable representation of the system YAML IR.

Instances are built only by `microservice_generator.loader.load_system`, which checks
every invariant documented here. Code that receives a `System` can rely on them.

Example:
    system = load_system(Path('shop.yaml').read_text())
    for application in system.applications:
        print(application.package_name, [router.prefix for router in system.routers_of(application)])
"""

from dataclasses import dataclass
from enum import Enum


class Primitive(Enum):
    """Standard UML primitive types with a Python and PostgreSQL mapping (mappings.md 4.6)."""

    STRING = 'String'
    INTEGER = 'Integer'
    BOOLEAN = 'Boolean'
    REAL = 'Real'


@dataclass(frozen=True)
class EntityRef:
    """A parameter or return type that refers to an entity by its IR id."""

    entity_id: str


type TypeRef = Primitive | EntityRef


class Multiplicity(Enum):
    """The multiplicities the IR allows; which ones are legal depends on the position."""

    ONE = '1'
    OPTIONAL = '0..1'
    MANY = '0..*'


class HttpMethod(Enum):
    """HTTP methods a route may use (MAP-05)."""

    GET = 'GET'
    POST = 'POST'
    PUT = 'PUT'
    PATCH = 'PATCH'
    DELETE = 'DELETE'


@dataclass(frozen=True)
class Ports:
    """Published host port and internal container port, each in 1..65535."""

    host: int
    container: int


@dataclass(frozen=True)
class ApplicationContainer:
    """A FastAPI application container (MAP-01).

    `package_name` is the Python package the generator emits for it: the container
    name with `-` replaced by `_`, lower-cased, and guaranteed to be a valid, unique
    Python identifier.
    """

    id: str
    name: str
    package_name: str
    ports: Ports
    database_ids: tuple[str, ...]


@dataclass(frozen=True)
class DatabaseContainer:
    """A PostgreSQL container (MAP-02)."""

    id: str
    name: str
    ports: Ports
    database: str
    volume: str


@dataclass(frozen=True)
class Parameter:
    """A method input. Multiplicity is ONE or OPTIONAL."""

    name: str
    type: TypeRef
    multiplicity: Multiplicity


@dataclass(frozen=True)
class Returns:
    """A method's single return value. Multiplicity is ONE, OPTIONAL or MANY."""

    type: TypeRef
    multiplicity: Multiplicity


@dataclass(frozen=True)
class Http:
    """The HTTP binding of a route: its method and its path relative to the router prefix."""

    method: HttpMethod
    path: str


@dataclass(frozen=True)
class Method:
    """A router, service or repository method.

    `http` is set exactly when the method belongs to a router. `calls` holds ids of
    service or repository methods.
    """

    id: str
    name: str
    parameters: tuple[Parameter, ...]
    returns: Returns | None
    calls: tuple[str, ...]
    http: Http | None

    def entity_ids(self) -> set[str]:
        """Ids of the entities this method takes or returns."""
        types = [parameter.type for parameter in self.parameters]
        if self.returns:
            types.append(self.returns.type)
        return {type_ref.entity_id for type_ref in types if isinstance(type_ref, EntityRef)}


@dataclass(frozen=True)
class Router:
    """A FastAPI router (MAP-08). Every method is a route and has `http` set."""

    id: str
    name: str
    container_id: str
    prefix: str
    depends_on: tuple[str, ...]
    methods: tuple[Method, ...]


@dataclass(frozen=True)
class Service:
    """A business service class (MAP-07)."""

    id: str
    name: str
    container_id: str
    depends_on: tuple[str, ...]
    methods: tuple[Method, ...]


@dataclass(frozen=True)
class Repository:
    """A data-access repository class (MAP-09). `depends_on` holds entity ids."""

    id: str
    name: str
    container_id: str
    depends_on: tuple[str, ...]
    methods: tuple[Method, ...]


@dataclass(frozen=True)
class Attribute:
    """A scalar entity column. Multiplicity is ONE or OPTIONAL."""

    name: str
    type: Primitive
    multiplicity: Multiplicity
    is_primary_key: bool


@dataclass(frozen=True)
class Association:
    """A many-to-one reference declared on the entity that holds the foreign key.

    `multiplicity` is ONE (NOT NULL) or OPTIONAL (nullable); the inverse end is
    always a collection.
    """

    id: str
    role: str
    target_id: str
    multiplicity: Multiplicity
    inverse_role: str


@dataclass(frozen=True)
class Entity:
    """A database table (MAP-06) with exactly one required Integer or String primary key."""

    id: str
    name: str
    container_id: str
    attributes: tuple[Attribute, ...]
    associations: tuple[Association, ...]

    @property
    def primary_key(self) -> Attribute:
        return next(attribute for attribute in self.attributes if attribute.is_primary_key)


@dataclass(frozen=True)
class ForeignKey:
    """The column an association generates on its owning entity (SQL-03 to SQL-06).

    `name` is `<role>_<target primary key>`; `type` is the target primary key's type.
    """

    name: str
    type: Primitive
    multiplicity: Multiplicity
    association: Association


@dataclass(frozen=True)
class System:
    """The whole validated system model."""

    name: str
    applications: tuple[ApplicationContainer, ...]
    databases: tuple[DatabaseContainer, ...]
    routers: tuple[Router, ...]
    services: tuple[Service, ...]
    repositories: tuple[Repository, ...]
    entities: tuple[Entity, ...]

    def routers_of(self, application: ApplicationContainer) -> tuple[Router, ...]:
        return tuple(router for router in self.routers if router.container_id == application.id)

    def services_of(self, application: ApplicationContainer) -> tuple[Service, ...]:
        return tuple(service for service in self.services if service.container_id == application.id)

    def repositories_of(self, application: ApplicationContainer) -> tuple[Repository, ...]:
        return tuple(
            repository for repository in self.repositories if repository.container_id == application.id
        )

    def entities_of(self, application: ApplicationContainer) -> tuple[Entity, ...]:
        """Entities of every database the application depends on."""
        return tuple(entity for entity in self.entities if entity.container_id in application.database_ids)

    def databases_of(self, application: ApplicationContainer) -> tuple[DatabaseContainer, ...]:
        """The databases the application depends on, in container order."""
        return tuple(database for database in self.databases if database.id in application.database_ids)

    def inverse_associations(self, entity: Entity) -> tuple[tuple[Entity, Association], ...]:
        """Each (owner, association) whose reference end targets `entity`."""
        return tuple(
            (owner, association)
            for owner in self.entities
            for association in owner.associations
            if association.target_id == entity.id
        )

    def entity(self, entity_id: str) -> Entity:
        return next(entity for entity in self.entities if entity.id == entity_id)

    def foreign_keys(self, entity: Entity) -> tuple[ForeignKey, ...]:
        """The foreign-key columns `entity` holds, in association order."""
        keys = []
        for association in entity.associations:
            target_key = self.entity(association.target_id).primary_key
            keys.append(
                ForeignKey(
                    f'{association.role}_{target_key.name}',
                    target_key.type,
                    association.multiplicity,
                    association,
                )
            )
        return tuple(keys)
