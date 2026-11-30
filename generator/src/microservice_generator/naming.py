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
from microservice_generator.ir import ApplicationContainer, Entity, System
from microservice_generator.syntax import is_python_identifier

_WORD_BOUNDARY = re.compile(r'(?<=[a-z0-9])(?=[A-Z])|(?<=[A-Z])(?=[A-Z][a-z])')

ROUTER_MODULE_GLOBALS = frozenset({'fastapi', 'schemas', 'router', 'not_implemented'})
"""Names a generated router module defines at module level, so handlers must not use them."""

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


def snake_case(name: str) -> str:
    """Split camelCase and PascalCase words with `_` and lower-case the result."""
    return _WORD_BOUNDARY.sub('_', name).lower()


def schema_name(entity: Entity) -> str:
    """The Pydantic schema class for an entity, e.g. `OrderSchema`."""
    return f'{entity.name}Schema'


def _require_unique(names: list[str], location: str, what: str) -> None:
    for name in sorted(name for name, count in Counter(names).items() if count > 1):
        raise IRError(location, f'more than one {what} maps to the Python name {name!r}')


def _require_identifier(name: str, location: str, source: str) -> None:
    if not is_python_identifier(name):
        raise IRError(location, f'{source!r} becomes {name!r}, which is not a usable Python identifier')


def check_application(
    system: System, application: ApplicationContainer, entities: tuple[Entity, ...]
) -> None:
    """Raise `IRError` if the generated Python names for `application` would collide."""
    routers = system.routers_of(application)
    for router in routers:
        _require_identifier(snake_case(router.name), f'classes.{router.id}.name', router.name)
        for method in router.methods:
            location = f'classes.{router.id}.methods.{method.id}.name'
            function = snake_case(method.name)
            _require_identifier(function, location, method.name)
            if function in ROUTER_MODULE_GLOBALS:
                raise IRError(location, f'{function!r} is reserved in generated router modules')
        _require_unique(
            [snake_case(method.name) for method in router.methods], f'classes.{router.id}', 'route'
        )
    _require_unique([snake_case(router.name) for router in routers], f'containers.{application.id}', 'router')
    _require_unique([schema_name(entity) for entity in entities], f'containers.{application.id}', 'entity')
    for entity in entities:
        fields = [attribute.name for attribute in entity.attributes]
        fields += [key.name for key in system.foreign_keys(entity)]
        for field in fields:
            if field.startswith('model_') or field in PYDANTIC_RESERVED:
                raise IRError(
                    f'classes.{entity.id}', f'column {field!r} would shadow a pydantic.BaseModel attribute'
                )
