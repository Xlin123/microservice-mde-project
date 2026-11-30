"""Render one FastAPI `APIRouter` module per «Router» (MAP-04, MAP-08).

Path placeholders become path parameters, other primitive inputs become query
parameters, and entity inputs become the JSON body. Handlers raise 501 until they
are wired to service stubs.

Example:
    source = router_module(router, 'order_service', {'order': 'schemas.OrderSchema'})
"""

from collections.abc import Mapping

from microservice_generator.emit.source import module
from microservice_generator.emit.types import python_type
from microservice_generator.ir import Method, Multiplicity, Router
from microservice_generator.naming import snake_case


def registration_key(method: Method) -> tuple[int, ...]:
    """Sort key placing fixed segments before placeholders at the first difference.

    Starlette tries routes in registration order, so `/latest` must come before
    `/{order_id}` or it would be captured as an id.
    """
    segments = [segment for segment in method.http.path.split('/') if segment]
    return tuple(1 if segment.startswith('{') else 0 for segment in segments)


def router_module(router: Router, package: str, schema_names: Mapping[str, str]) -> str:
    uses_schemas = any(method.entity_ids() for method in router.methods)
    lines = ['import fastapi', '']
    if router.methods:
        lines.append(f'from {package}.app.errors import not_implemented')
    if uses_schemas:
        lines.append(f'from {package}.schemas import entities as schemas')
    lines += ['', f'router = fastapi.APIRouter(prefix={router.prefix!r}, tags=[{router.name!r}])']
    for method in sorted(router.methods, key=registration_key):
        lines += ['', ''] + _handler(router, method, schema_names)
    return module(f'HTTP routes of {router.name}.', lines)


def _handler(router: Router, method: Method, schema_names: Mapping[str, str]) -> list[str]:
    decorator_arguments = [repr(method.http.path)]
    if method.returns is None:
        decorator_arguments.append('status_code=204')
        returns = 'None'
    else:
        returns = python_type(method.returns.type, method.returns.multiplicity, schema_names)
    parameters = []
    for parameter in method.parameters:
        annotation = python_type(parameter.type, parameter.multiplicity, schema_names)
        default = ' = None' if parameter.multiplicity is Multiplicity.OPTIONAL else ''
        parameters.append(f'{parameter.name}: {annotation}{default}')
    # Keyword-only parameters keep the model's order even when optional inputs
    # come before required ones.
    signature = f'*, {", ".join(parameters)}' if parameters else ''
    operation = f'{router.name}.{method.name}'
    return [
        f'@router.{method.http.method.value.lower()}({", ".join(decorator_arguments)})',
        f'def {snake_case(method.name)}({signature}) -> {returns}:',
        f'    raise not_implemented({operation!r})',
    ]
