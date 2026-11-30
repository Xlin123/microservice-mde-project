"""Render the FastAPI application entry point and its shared error helper.

Example:
    source = main_module(application, routers)
"""

from microservice_generator.emit.source import module
from microservice_generator.ir import ApplicationContainer, DatabaseContainer, Router
from microservice_generator.naming import engine_function, snake_case


def main_module(
    application: ApplicationContainer, routers: tuple[Router, ...], databases: tuple[DatabaseContainer, ...]
) -> str:
    """`app/main.py`, exposing `app` for an ASGI server such as uvicorn.

    With databases, a lifespan creates one engine per database at startup, stored as
    `app.state.<database>_engine`, so missing configuration stops the service before
    it accepts requests.
    """
    package = application.package_name
    lines = ['import contextlib', ''] if databases else []
    lines += ['import fastapi', '']
    if databases:
        lines.append(f'from {package}.db import session')
    if routers:
        modules = ', '.join(snake_case(router.name) for router in routers)
        lines.append(f'from {package}.routers import {modules}')
    arguments = [f'title={application.name!r}', 'redirect_slashes=False']
    if databases:
        engines = [engine_function(database) for database in databases]
        lines += [
            '',
            '',
            '@contextlib.asynccontextmanager',
            'async def lifespan(app: fastapi.FastAPI):',
        ]
        lines += [f'    app.state.{engine} = session.{engine}()' for engine in engines]
        lines += ['    try:', '        yield', '    finally:']
        lines += [f'        app.state.{engine}.dispose()' for engine in engines]
        lines.append('')
        arguments.append('lifespan=lifespan')
    # redirect_slashes=False keeps every URL exactly as modelled: the route "/" under
    # the prefix "/orders" is served at "/orders/" only (CON-39).
    lines += ['', f'app = fastapi.FastAPI({", ".join(arguments)})']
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
