"""Check that a project's own pyproject.toml still lists what the generated code needs.

The file belongs to the user once scaffolded, so the generator never rewrites it. It
compares dependency names only: the committed uv.lock enforces versions.

Example:
    missing = missing_dependencies(required=rendered, existing=on_disk)
    assert missing == ()
"""

import re
import tomllib
from dataclasses import dataclass

_NAME = re.compile(r'[A-Za-z0-9](?:[A-Za-z0-9._-]*[A-Za-z0-9])?')


class ManifestError(ValueError):
    """A project's pyproject.toml cannot be read as a project manifest."""


@dataclass(frozen=True)
class MissingDependency:
    """A distribution the generated code needs, absent from `group` of the manifest.

    `group` is `dependencies` for runtime requirements, otherwise the dependency group.
    """

    group: str
    name: str

    def __str__(self) -> str:
        return f'{self.name} ({self.group})'


def missing_dependencies(required: str, existing: str) -> tuple[MissingDependency, ...]:
    """Each dependency `required` lists that `existing` does not, in the same group.

    Both arguments are pyproject.toml text. Raises `ManifestError` if `existing` is
    not valid TOML or has a malformed dependency list.
    """
    wanted = _groups(_parse(required))
    present = _groups(_parse(existing))
    return tuple(
        MissingDependency(group, name)
        for group, names in wanted.items()
        for name in sorted(names - present.get(group, set()))
    )


def _parse(text: str) -> dict:
    try:
        return tomllib.loads(text)
    except tomllib.TOMLDecodeError as error:
        raise ManifestError(f'not valid TOML: {error}') from error


def _groups(manifest: dict) -> dict[str, set[str]]:
    project = manifest.get('project', {})
    groups = {'dependencies': _names(project.get('dependencies', []), 'project.dependencies')}
    for group, entries in manifest.get('dependency-groups', {}).items():
        groups[group] = _names(entries, f'dependency-groups.{group}')
    return groups


def _names(entries: object, location: str) -> set[str]:
    if not isinstance(entries, list):
        raise ManifestError(f'{location} must be a list')
    names = set()
    for entry in entries:
        # A dependency group may include another group as a table; only requirement
        # strings name distributions.
        if not isinstance(entry, str):
            continue
        match = _NAME.match(entry.strip())
        if match is None:
            raise ManifestError(f'{location} has a requirement without a name: {entry!r}')
        names.add(_normalise(match.group()))
    return names


def _normalise(name: str) -> str:
    """The PEP 503 normalised form: lower case, runs of `-`, `_` and `.` become `-`."""
    return re.sub(r'[-_.]+', '-', name).lower()
