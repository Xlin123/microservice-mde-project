"""Build a validated `System` from IR text.

The IR format is `documentation/generalized-system-schema.yaml`. Unknown keys are
rejected rather than ignored, so a typo cannot silently drop part of the model.

Example:
    system = load_system(Path('shop.yaml').read_text(encoding='utf-8'))
"""

from collections.abc import Iterator
from dataclasses import dataclass

from microservice_generator import rules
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
        name = self.string()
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
    for class_id, node in top['classes'].entries() if 'classes' in top else ():
        match kinds[class_id]:
            case 'router':
                routers.append(_router(class_id, node))
            case 'service':
                services.append(_service_or_repository(Service, class_id, node))
            case 'repository':
                repositories.append(_service_or_repository(Repository, class_id, node))
            case 'entity':
                entities.append(_entity(class_id, node))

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
            fields = entry.fields(('name', 'kind', 'ports'), ('depends_on',))
            name = fields['name'].string()
            package = package_name(name)
            if package is None:
                raise fields['name'].fail(
                    f'{name!r} cannot be a Python package name; use letters, digits, "_" and "-"'
                )
            depends_on = fields['depends_on'].id_list() if 'depends_on' in fields else ()
            applications.append(
                ApplicationContainer(container_id, name, package, _ports(fields['ports']), depends_on)
            )
        elif kind.value == 'database':
            fields = entry.fields(('name', 'kind', 'ports', 'database', 'volume'))
            databases.append(
                DatabaseContainer(
                    container_id,
                    fields['name'].string(),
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
    for class_id, entry in node.entries():
        if not isinstance(entry.value, dict) or 'kind' not in entry.value:
            raise entry.fail("must be a mapping with a 'kind'")
        kind = entry.child('kind')
        if kind.value not in ('router', 'service', 'repository', 'entity'):
            raise kind.fail('must be "router", "service", "repository" or "entity"')
        kinds[class_id] = kind.value
    return kinds


def _router(class_id: str, node: _Node) -> Router:
    fields = node.fields(('name', 'kind', 'container', 'prefix'), ('depends_on', 'methods'))
    prefix = fields['prefix'].string()
    problem = router_prefix_problem(prefix)
    if problem:
        raise fields['prefix'].fail(f'{prefix!r} {problem}')
    methods = _methods(fields['methods'], is_router=True) if 'methods' in fields else ()
    return Router(
        id=class_id,
        name=fields['name'].identifier(),
        container_id=fields['container'].string(),
        prefix=prefix,
        depends_on=fields['depends_on'].id_list() if 'depends_on' in fields else (),
        methods=methods,
    )


def _service_or_repository(kind: type[Service] | type[Repository], class_id: str, node: _Node):
    fields = node.fields(('name', 'kind', 'container'), ('depends_on', 'methods'))
    return kind(
        id=class_id,
        name=fields['name'].identifier(),
        container_id=fields['container'].string(),
        depends_on=fields['depends_on'].id_list() if 'depends_on' in fields else (),
        methods=_methods(fields['methods'], is_router=False) if 'methods' in fields else (),
    )


def _methods(node: _Node, is_router: bool) -> tuple[Method, ...]:
    methods = []
    for method_id, entry in node.entries():
        fields = entry.fields(('name',), ('calls', 'http', 'parameters', 'returns'))
        if is_router and 'http' not in fields:
            raise entry.fail('router methods must have "http" (CON-03)')
        if not is_router and 'http' in fields:
            raise fields['http'].fail('only router methods may have "http"')
        methods.append(
            Method(
                id=method_id,
                name=fields['name'].identifier(),
                parameters=_parameters(fields['parameters']) if 'parameters' in fields else (),
                returns=_returns(fields['returns']) if 'returns' in fields else None,
                calls=fields['calls'].id_list() if 'calls' in fields else (),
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
        return EntityRef(name)


def _parameters(node: _Node) -> tuple[Parameter, ...]:
    parameters = []
    for name, entry in node.entries():
        fields = entry.fields(('type',), ('multiplicity',))
        if not is_python_identifier(name):
            raise entry.fail(f'{name!r} must be an ASCII Python identifier, not a keyword or dunder name')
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


def _entity(class_id: str, node: _Node) -> Entity:
    fields = node.fields(('name', 'kind', 'container', 'attributes'), ('associations',))
    attributes = []
    for name, entry in fields['attributes'].entries():
        attribute_fields = entry.fields(('type',), ('multiplicity', 'primary_key'))
        if not is_python_identifier(name):
            raise entry.fail(f'{name!r} must be an ASCII Python identifier, not a keyword or dunder name')
        try:
            primitive = Primitive(attribute_fields['type'].value)
        except ValueError:
            raise attribute_fields['type'].fail(
                'must be String, Integer, Boolean or Real; reference entities through "associations"'
            ) from None
        attributes.append(
            Attribute(
                name=name,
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
        inverse_fields = association_fields['inverse'].fields(('role', 'multiplicity'))
        inverse_fields['multiplicity'].multiplicity((Multiplicity.MANY,))
        associations.append(
            Association(
                id=association_id,
                role=association_fields['role'].identifier(),
                target_id=association_fields['target'].string(),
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
        name=fields['name'].identifier(),
        container_id=fields['container'].string(),
        attributes=tuple(attributes),
        associations=tuple(associations),
    )
