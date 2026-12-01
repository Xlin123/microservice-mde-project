"""Syntax rules for names and URL paths that the generator emits into code and file paths.

These are deliberately narrower than the EVL rules (ASCII only, a small path
alphabet), because every accepted string ends up in generated source or on disk.

Example:
    assert is_python_identifier('order_id')
    assert package_name('order-service') == 'order_service'
    assert package_name('OrderApplication') == 'order_application'
    assert path_parameters('/{order_id}/items') == ('order_id',)
"""

import keyword
import re

_WORD_BOUNDARY = re.compile(r'(?<=[a-z0-9])(?=[A-Z])|(?<=[A-Z])(?=[A-Z][a-z])')
_PATH_LITERAL = re.compile(r'[A-Za-z0-9._~-]+')
_PATH_PARAMETER = re.compile(r'\{([A-Za-z_][A-Za-z0-9_]*)\}')
_PROJECT_NAME = re.compile(r'[a-z0-9]+(?:-[a-z0-9]+)*')


def is_python_identifier(name: str) -> bool:
    """True for an ASCII Python identifier that is not a keyword or a dunder name."""
    return (
        name.isascii() and name.isidentifier() and not keyword.iskeyword(name) and not name.startswith('__')
    )


def snake_case(name: str) -> str:
    """Split camelCase and PascalCase words with `_` and lower-case the result."""
    return _WORD_BOUNDARY.sub('_', name).lower()


def package_name(container_name: str) -> str | None:
    """The Python package name for a container, or None if it cannot be one.

    `-` becomes `_` and the result is snake_case, so `OrderApplication` and
    `order-application` both become `order_application`. Anything else that is not
    identifier-safe, including `/`, `\\` and `.`, makes the name unusable.
    """
    candidate = snake_case(container_name.replace('-', '_'))
    return candidate if is_python_identifier(candidate) else None


def project_name(package: str) -> str | None:
    """The project directory and distribution name for `package`, or None if it cannot be one.

    `_` becomes `-`, so `order_application` becomes `order-application`. The result must
    be a normalised distribution name that starts and ends with a letter or digit, so it
    is never read as a command-line option.

    Example:
        assert project_name('order_application') == 'order-application'
    """
    candidate = package.replace('_', '-')
    return candidate if _PROJECT_NAME.fullmatch(candidate) else None


def _literal_segment_problem(segment: str) -> str | None:
    if segment in ('.', '..'):
        return f'segment {segment!r} is not allowed'
    if not _PATH_LITERAL.fullmatch(segment):
        return f'segment {segment!r} may only contain letters, digits and . _ ~ -'
    return None


def router_prefix_problem(prefix: str) -> str | None:
    """Why `prefix` is not a valid router prefix (CON-02, CON-34, CON-35), or None."""
    if not prefix.startswith('/') or prefix == '/' or prefix.endswith('/'):
        return 'must start with "/", must not end with "/", and must not be "/" alone'
    for segment in prefix[1:].split('/'):
        if not segment:
            return 'must not contain "//"'
        problem = _literal_segment_problem(segment)
        if problem:
            return problem
    return None


def route_path_problem(path: str) -> str | None:
    """Why `path` is not a valid route path (CON-07, CON-35 to CON-37), or None."""
    if path == '/':
        return None
    if not path.startswith('/') or path.endswith('/'):
        return 'must be "/" or start with "/" and not end with "/"'
    names = []
    for segment in path[1:].split('/'):
        if not segment:
            return 'must not contain "//"'
        parameter = _PATH_PARAMETER.fullmatch(segment)
        if parameter:
            names.append(parameter.group(1))
            continue
        if '{' in segment or '}' in segment:
            return f'placeholder {segment!r} must be a whole segment of the form {{name}}'
        problem = _literal_segment_problem(segment)
        if problem:
            return problem
    if len(names) != len(set(names)):
        return 'repeats a path parameter name'
    return None


def path_parameters(path: str) -> tuple[str, ...]:
    """Names of the `{name}` placeholders in a path already accepted by `route_path_problem`."""
    return tuple(match.group(1) for match in _PATH_PARAMETER.finditer(path))


def route_pattern(prefix: str, path: str) -> str:
    """The full URL with placeholder names erased, for detecting duplicate routes (CON-29)."""
    return _PATH_PARAMETER.sub('{}', prefix + path)
