"""Render `db/session.py`: database engines configured only from the environment.

Each database the application depends on gets one engine factory reading its URL
from `<DATABASE>_URL`, e.g. `ORDERS_DB_URL`. A missing variable raises an error
naming the variable, never the URL, and there is no default database.

Example:
    source = session_module(system.databases_of(application))
"""

from microservice_generator.emit.source import module
from microservice_generator.ir import DatabaseContainer
from microservice_generator.naming import engine_function, url_variable


def session_module(databases: tuple[DatabaseContainer, ...]) -> str:
    lines = ['import os', '']
    if databases:
        lines += ['import sqlalchemy', '']
    lines += [
        '',
        'class MissingDatabaseUrl(RuntimeError):',
        '    """A database URL environment variable is unset or empty."""',
        '',
        '',
        'def _database_url(variable: str) -> str:',
        '    url = os.environ.get(variable)',
        '    if not url:',
        "        raise MissingDatabaseUrl(f'set {variable} to the database URL, e.g. postgresql+psycopg://...')",
        '    return url',
    ]
    for database in databases:
        variable = url_variable(database)
        lines += [
            '',
            '',
            f'def {engine_function(database)}() -> sqlalchemy.Engine:',
            f'    """The engine for the {database.name} database, from {variable}."""',
            f'    return sqlalchemy.create_engine(_database_url({variable!r}))',
        ]
    return module('Database engines, configured only from the environment.', lines)
