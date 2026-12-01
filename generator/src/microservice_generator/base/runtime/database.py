"""Database URLs from the environment, shared by every generated service.

Copied verbatim from microservice_generator.base.runtime; do not edit the copy.

`<NAME>_URL` holds the URL. If `<NAME>_PASSWORD_FILE` is also set, the URL must not
carry a password: it is read from that file, such as a Docker secret. Errors name
variables and paths, never URLs or passwords.

Example:
    engine = sqlalchemy.create_engine(database.url('ORDERS_DB_URL'))
"""

import os
from pathlib import Path

import sqlalchemy
from sqlalchemy import exc

MAX_PASSWORD_BYTES = 4096


class MissingDatabaseUrl(RuntimeError):
    """A database URL environment variable is unset or empty."""


class DatabaseConfigurationError(RuntimeError):
    """A database URL or password file is present but unusable."""


def url(variable: str) -> sqlalchemy.URL:
    """The database URL in `variable`, with the password from its password file, if set."""
    text = os.environ.get(variable)
    if not text:
        raise MissingDatabaseUrl(f'set {variable} to the database URL, e.g. postgresql+psycopg://...')
    try:
        parsed = sqlalchemy.make_url(text)
    except exc.ArgumentError:
        # SQLAlchemy's message quotes the URL, password included, so drop it.
        raise DatabaseConfigurationError(f'{variable} is not a valid database URL') from None
    password_variable = f'{variable.removesuffix("_URL")}_PASSWORD_FILE'
    password_path = os.environ.get(password_variable)
    if not password_path:
        return parsed
    if parsed.password is not None:
        raise DatabaseConfigurationError(
            f'{variable} carries a password and {password_variable} is set; use only one'
        )
    return parsed.set(password=_read_password(Path(password_path), password_variable))


def _read_password(path: Path, variable: str) -> str:
    try:
        with path.open('rb') as handle:
            data = handle.read(MAX_PASSWORD_BYTES + 1)
    except OSError as error:
        raise DatabaseConfigurationError(f'cannot read {variable} at {path}: {error.strerror}') from None
    if len(data) > MAX_PASSWORD_BYTES:
        raise DatabaseConfigurationError(f'{variable} at {path} is larger than {MAX_PASSWORD_BYTES} bytes')
    try:
        password = data.decode('utf-8').removesuffix('\n')
    except UnicodeDecodeError:
        raise DatabaseConfigurationError(f'{variable} at {path} is not valid UTF-8') from None
    if not password:
        raise DatabaseConfigurationError(f'{variable} at {path} is empty')
    return password
