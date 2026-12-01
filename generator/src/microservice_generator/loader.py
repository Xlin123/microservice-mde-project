"""Build a validated `System` from IR text.

The IR format is `documentation/generalized-system-schema.yaml`; `output/system.yaml`,
produced from the UML model, is the reference instance. Unknown keys are rejected rather
than ignored, so a typo cannot silently drop part of the model.

Elements are identified by their canonical qualified names (`qualified.join`):
containers by name, classes and entities as `<container>.<class>`, and methods as
`<container>.<class>.<method>`.

Example:
    system = load_system(Path('shop.yaml').read_text(encoding='utf-8'))
"""

from collections.abc import Iterator
from dataclasses import dataclass

from microservice_generator import qualified, rules
from microservice_generator.errors import IRError
from microservice_generator.ir import (
    ApplicationContainer,
    Association,
    Attribute,
    DatabaseContainer,
    Entity,
    EntityRef,
    Http,
    HttpMethod,
    Method,
    Multiplicity,
    Parameter,
    Ports,
    Primitive,
    Repository,
    Returns,
    Router,
    Service,
    System,
    TypeRef,
)
from microservice_generator.syntax import (
    is_python_identifier,
    package_name,
    route_path_problem,
    router_prefix_problem,
)
from microservice_generator.yaml_source import parse_yaml

SUPPORTED_VERSION = '1.0'

_INPUT_MULTIPLICITIES = (Multiplicity.ONE, Multiplicity.OPTIONAL)
_RETURN_MULTIPLICITIES = (Multiplicity.ONE, Multiplicity.OPTIONAL, Multiplicity.MANY)


@dataclass(frozen=True)
class _Node:
    """A parsed YAML value together with its dotted location in the IR."""

    value: object
    location: str

    def fail(self, message: str) -> IRError:
        return IRError(self.location, message)

    def child(self, key: str) -> '_Node':
        assert isinstance(self.value, dict)
        return _Node(self.value[key], f'{self.location}.{key}' if self.location else key)

    def fields(self, required: tuple[str, ...], optional: tuple[str, ...] = ()) -> dict[str, '_Node']:
        """The mapping's entries, after checking that no key is missing or unknown."""
        if not isinstance(self.value, dict):
            raise self.fail('must be a mapping')
        for key in self.value:
            if not isinstance(key, str):
                raise self.fail(f'key {key!r} must be a string')
            if key not in required and key not in optional:
                raise self.fail(f'unknown key {key!r}')
        for key in required:
            if key not in self.value:
                raise self.fail(f'missing required key {key!r}')
        return {key: self.child(key) for key in self.value}

    def entries(self) -> Iterator[tuple[str, '_Node']]:
        """Each (id, value) pair of a mapping keyed by ids."""
        if not isinstance(self.value, dict):
            raise self.fail('must be a mapping')
        for key in self.value:
            if not isinstance(key, str) or not key:
                raise self.fail(f'key {key!r} must be a non-empty string')
            yield key, self.child(key)

    def string(self) -> str:
        if not isinstance(self.value, str) or not self.value or self.value != self.value.strip():
            raise self.fail('must be a non-empty string without leading or trailing whitespace')
        return self.value

    def identifier(self) -> str:
        return self.require_identifier(self.string())

    def require_identifier(self, name: str) -> str:
        """`name` (this value, or this node's key) if it is a usable Python identifier."""
        if not is_python_identifier(name):
            raise self.fail(f'{name!r} must be an ASCII Python identifier, not a keyword or dunder name')
        return name

    def port(self) -> int:
        # bool is a subclass of int, and YAML reads `yes` as True.
        if isinstance(self.value, bool) or not isinstance(self.value, int) or not 1 <= self.value <= 65535:
            raise self.fail('must be an integer in 1..65535')
        return self.value

    def boolean(self) -> bool:
        if not isinstance(self.value, bool):
            raise self.fail('must be true or false')
        return self.value

    def id_list(self) -> tuple[str, ...]:
        if not isinstance(self.value, list):
            raise self.fail('must be a list of ids')
        ids = []
        for index, item in enumerate(self.value):
            ids.append(_Node(item, f'{self.location}[{index}]').string())
        if len(ids) != len(set(ids)):
            raise self.fail('must not repeat an id')
        return tuple(ids)

    def qualified(self, parts: int, text: str | None = None) -> tuple[str, ...]:
        """The `parts` segments of this qualified-name value (or of `text`, e.g. a key)."""
        name = self.string() if text is None else text
        segments = qualified.split(name)
        if segments is None or len(segments) != parts:
            shape = '.'.join(('<container>', '<class>', '<method>')[:parts])
            raise self.fail(f'{name!r} must be a qualified name of the form {shape}')
        return segments

    def qualified_list(self, parts: int) -> tuple[str, ...]:
        """Canonical qualified names from a list, with no repeats."""
        if not isinstance(self.value, list):
            raise self.fail('must be a list of qualified names')
        names = tuple(
            qualified.join(*_Node(item, f'{self.location}[{index}]').qualified(parts))
            for index, item in enumerate(self.value)
        )
        if len(names) != len(set(names)):
            raise self.fail('must not repeat a name')
        return names

    def multiplicity(self, allowed: tuple[Multiplicity, ...]) -> Multiplicity:
        choices = ', '.join(f'"{m.value}"' for m in allowed)
        try:
            multiplicity = Multiplicity(self.value)
        except ValueError:
            raise self.fail(f'must be one of {choices} (quoted)') from None
        if multiplicity not in allowed:
            raise self.fail(f'must be one of {choices}')
        return multiplicity


def load_system(text: str) -> System:
    """Parse and validate IR text.

    Raises `IRError` naming the first problem found. Nothing is returned unless every
    structural check and every rule in `microservice_generator.rules` passes.
    """
    root = _Node(parse_yaml(text), '')
    if not isinstance(root.value, dict):
        raise IRError('<document>', 'the IR must be a mapping')
    top = root.fields(('version', 'model', 'containers'), ('classes',))
    if top['version'].value != SUPPORTED_VERSION:
        raise top['version'].fail(f'must be "{SUPPORTED_VERSION}" (quoted)')
    model_name = top['model'].fields(('name',))['name'].string()

    applications, databases = _containers(top['containers'])
    kinds = _class_kinds(top['classes']) if 'classes' in top else {}
    routers, services, repositories, entities = [], [], [], []
    for key, node in top['classes'].entries() if 'classes' in top else ():
        match kinds[key]:
            case 'router':
                routers.append(_router(key, node))
            case 'service':
                services.append(_service_or_repository(Service, key, node))
            case 'repository':
                repositories.append(_service_or_repository(Repository, key, node))
            case 'entity':
                entities.append(_entity(key, node))

    system = System(
        name=model_name,
        applications=tuple(applications),
        databases=tuple(databases),
        routers=tuple(routers),
        services=tuple(services),
        repositories=tuple(repositories),
        entities=tuple(entities),
    )
    rules.check(system)
    return system


def _containers(node: _Node) -> tuple[list[ApplicationContainer], list[DatabaseContainer]]:
    applications, databases = [], []
    for container_id, entry in node.entries():
        if not isinstance(entry.value, dict):
            raise entry.fail('must be a mapping')
        kind = entry.child('kind') if 'kind' in entry.value else None
        if kind is None:
            raise entry.fail("missing required key 'kind'")
        if kind.value == 'application':
            fields = entry.fields(('kind', 'ports'), ('depends_on',))
            package = package_name(container_id)
            if package is None:
                raise entry.fail(
                    f'{container_id!r} cannot be a Python package name; use letters, digits, "_" and "-"'
                )
            depends_on = fields['depends_on'].id_list() if 'depends_on' in fields else ()
            applications.append(
                ApplicationContainer(container_id, container_id, package, _ports(fields['ports']), depends_on)
            )
        elif kind.value == 'database':
            fields = entry.fields(('kind', 'ports', 'database', 'volume'))
            databases.append(
                DatabaseContainer(
                    container_id,
                    container_id,
                    _ports(fields['ports']),
                    fields['database'].string(),
                    fields['volume'].string(),
                )
            )
        else:
            raise kind.fail('must be "application" or "database"')
    return applications, databases


def _ports(node: _Node) -> Ports:
    fields = node.fields(('host', 'container'))
    return Ports(fields['host'].port(), fields['container'].port())


def _class_kinds(node: _Node) -> dict[str, str]:
    """Every class id with its kind, so references can be checked while building classes."""
    kinds = {}
    for key, entry in node.entries():
        if not isinstance(entry.value, dict) or 'kind' not in entry.value:
            raise entry.fail("must be a mapping with a 'kind'")
        kind = entry.child('kind')
        if kind.value not in ('router', 'service', 'repository', 'entity'):
            raise kind.fail('must be "router", "service", "repository" or "entity"')
        kinds[key] = kind.value
    return kinds


def _class_identity(key: str, entry: _Node, container: _Node) -> tuple[str, str, str]:
    """(canonical id, class name, container name) for a class keyed `<container>.<class>`."""
    container_name, class_name = entry.qualified(2, key)
    if container.string() != container_name:
        raise container.fail(f'must be {container_name!r}, the container named in the key {key!r}')
    entry.require_identifier(class_name)
    return qualified.join(container_name, class_name), class_name, container_name


def _router(key: str, node: _Node) -> Router:
    fields = node.fields(('kind', 'container', 'prefix'), ('depends_on', 'methods'))
    class_id, name, container = _class_identity(key, node, fields['container'])
    prefix = fields['prefix'].string()
    problem = router_prefix_problem(prefix)
    if problem:
        raise fields['prefix'].fail(f'{prefix!r} {problem}')
    return Router(
        id=class_id,
        name=name,
        container_id=container,
        prefix=prefix,
        depends_on=fields['depends_on'].qualified_list(2) if 'depends_on' in fields else (),
        methods=_methods(fields['methods'], class_id, is_router=True) if 'methods' in fields else (),
    )


def _service_or_repository(kind: type[Service] | type[Repository], key: str, node: _Node):
    fields = node.fields(('kind', 'container'), ('depends_on', 'methods'))
    class_id, name, container = _class_identity(key, node, fields['container'])
    return kind(
        id=class_id,
        name=name,
        container_id=container,
        depends_on=fields['depends_on'].qualified_list(2) if 'depends_on' in fields else (),
        methods=_methods(fields['methods'], class_id, is_router=False) if 'methods' in fields else (),
    )


def _methods(node: _Node, class_id: str, is_router: bool) -> tuple[Method, ...]:
    methods = []
    for name, entry in node.entries():
        fields = entry.fields((), ('calls', 'http', 'parameters', 'returns'))
        entry.require_identifier(name)
        if is_router and 'http' not in fields:
            raise entry.fail('router methods must have "http" (CON-03)')
        if not is_router and 'http' in fields:
            raise fields['http'].fail('only router methods may have "http"')
        methods.append(
            Method(
                id=f'{class_id}.{name}',
                name=name,
                parameters=_parameters(fields['parameters']) if 'parameters' in fields else (),
                returns=_returns(fields['returns']) if 'returns' in fields else None,
                calls=fields['calls'].qualified_list(3) if 'calls' in fields else (),
                http=_http(fields['http']) if 'http' in fields else None,
            )
        )
    return tuple(methods)


def _http(node: _Node) -> Http:
    fields = node.fields(('method', 'path'))
    try:
        method = HttpMethod(fields['method'].value)
    except ValueError:
        raise fields['method'].fail('must be GET, POST, PUT, PATCH or DELETE') from None
    path = fields['path'].string()
    problem = route_path_problem(path)
    if problem:
        raise fields['path'].fail(f'{path!r} {problem}')
    return Http(method, path)


def _type_ref(node: _Node) -> TypeRef:
    name = node.string()
    try:
        return Primitive(name)
    except ValueError:
        return EntityRef(qualified.join(*node.qualified(2)))


def _parameters(node: _Node) -> tuple[Parameter, ...]:
    parameters = []
    for name, entry in node.entries():
        fields = entry.fields(('type',), ('multiplicity',))
        entry.require_identifier(name)
        multiplicity = (
            fields['multiplicity'].multiplicity(_INPUT_MULTIPLICITIES)
            if 'multiplicity' in fields
            else Multiplicity.ONE
        )
        parameters.append(Parameter(name, _type_ref(fields['type']), multiplicity))
    return tuple(parameters)


def _returns(node: _Node) -> Returns:
    fields = node.fields(('type',), ('multiplicity',))
    multiplicity = (
        fields['multiplicity'].multiplicity(_RETURN_MULTIPLICITIES)
        if 'multiplicity' in fields
        else Multiplicity.ONE
    )
    return Returns(_type_ref(fields['type']), multiplicity)


def _entity(key: str, node: _Node) -> Entity:
    fields = node.fields(('kind', 'container', 'attributes'), ('associations',))
    class_id, name, container = _class_identity(key, node, fields['container'])
    attributes = []
    for attribute_name, entry in fields['attributes'].entries():
        attribute_fields = entry.fields(('type',), ('multiplicity', 'primary_key'))
        entry.require_identifier(attribute_name)
        try:
            primitive = Primitive(attribute_fields['type'].value)
        except ValueError:
            raise attribute_fields['type'].fail(
                'must be String, Integer, Boolean or Real; reference entities through "associations"'
            ) from None
        attributes.append(
            Attribute(
                name=attribute_name,
                type=primitive,
                multiplicity=(
                    attribute_fields['multiplicity'].multiplicity(_INPUT_MULTIPLICITIES)
                    if 'multiplicity' in attribute_fields
                    else Multiplicity.ONE
                ),
                is_primary_key=(
                    attribute_fields['primary_key'].boolean() if 'primary_key' in attribute_fields else False
                ),
            )
        )
    associations = []
    for association_id, entry in fields['associations'].entries() if 'associations' in fields else ():
        association_fields = entry.fields(('role', 'target', 'inverse'), ('multiplicity',))
        if association_fields['role'].value != association_id:
            raise association_fields['role'].fail(f'must equal its key {association_id!r}')
        inverse_fields = association_fields['inverse'].fields(('role', 'multiplicity'))
        inverse_fields['multiplicity'].multiplicity((Multiplicity.MANY,))
        associations.append(
            Association(
                id=association_id,
                role=association_fields['role'].identifier(),
                target_id=qualified.join(*association_fields['target'].qualified(2)),
                multiplicity=(
                    association_fields['multiplicity'].multiplicity(_INPUT_MULTIPLICITIES)
                    if 'multiplicity' in association_fields
                    else Multiplicity.ONE
                ),
                inverse_role=inverse_fields['role'].identifier(),
            )
        )
    return Entity(
        id=class_id,
        name=name,
        container_id=container,
        attributes=tuple(attributes),
        associations=tuple(associations),
    )
