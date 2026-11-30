"""Render the FastAPI application entry point and its shared error helper.

Example:
    source = main_module(application, routers)
"""

from microservice_generator.emit.source import module
from microservice_generator.ir import ApplicationContainer, Router
from microservice_generator.naming import snake_case


def main_module(application: ApplicationContainer, routers: tuple[Router, ...]) -> str:
    """`app/main.py`, exposing `app` for an ASGI server such as uvicorn."""
    package = application.package_name
    lines = ['import fastapi', '']
    if routers:
        modules = ', '.join(snake_case(router.name) for router in routers)
        lines += [f'from {package}.routers import {modules}', '']
    # redirect_slashes=False keeps every URL exactly as modelled: the route "/" under
    # the prefix "/orders" is served at "/orders/" only (CON-39).
    lines.append(f'app = fastapi.FastAPI(title={application.name!r}, redirect_slashes=False)')
    lines += [f'app.include_router({snake_case(router.name)}.router)' for router in routers]
    return module(f'FastAPI application for {application.name}.', lines)


def errors_module() -> str:
    """`app/errors.py`, with the 501 response for routes that have no implementation yet."""
    lines = [
        'import fastapi',
        '',
        '',
        'def not_implemented(operation: str) -> fastapi.HTTPException:',
        '    """A 501 response naming the model operation that has no implementation."""',
        "    return fastapi.HTTPException(status_code=501, detail=f'{operation} is not implemented')",
    ]
    return module('Errors shared by the generated routes.', lines)
