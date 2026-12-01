"""Write generator output: replace generated packages whole, create missing client files.

Each service is written into its own project directory, `<output>/<project>/`.

Example:
    created = write_output(Path('out'), plan(system))
"""

import os
import secrets
import shutil
import tempfile
from collections.abc import Iterable
from pathlib import Path, PurePosixPath

from microservice_generator.layout import MARKER_FILE, ServiceOutput
from microservice_generator.manifest import ManifestError, missing_dependencies

MANIFEST = PurePosixPath('pyproject.toml')
MAX_MANIFEST_BYTES = 1024 * 1024


class OutputDirectoryError(Exception):
    """The output directory, or something in it, cannot be written safely."""


class ProjectManifestError(OutputDirectoryError):
    """A project's existing pyproject.toml lacks dependencies the generated code needs."""


def write_output(output_dir: Path, services: Iterable[ServiceOutput]) -> list[PurePosixPath]:
    """Write every service and return the client files that were newly created.

    Returned paths are relative to `output_dir`. Every target is checked before
    anything is written, so a refused target leaves the output directory untouched.
    Client files that already exist are never opened, changed or deleted.
    """
    services = tuple(services)
    for service in services:
        for relative in (*service.generated_files, *service.client_files):
            _check_relative(relative)
        project_dir = output_dir / service.project
        _check_project(project_dir)
        _check_flat_layout(output_dir, service)
        _check_replaceable(project_dir / service.generated_package)
        _check_manifest(project_dir, service)
    output_dir.mkdir(parents=True, exist_ok=True)
    created = []
    for service in services:
        project_dir = output_dir / service.project
        project_dir.mkdir(exist_ok=True)
        _replace_generated(project_dir, service.generated_package, service.generated_files)
        project = PurePosixPath(service.project)
        created += [project / relative for relative in _create_missing(project_dir, service.client_files)]
    return created


def _check_relative(relative: PurePosixPath) -> None:
    if (
        relative.is_absolute()
        or not relative.parts
        or any(part in ('', '.', '..') for part in relative.parts)
    ):
        raise ValueError(f'refusing to write outside the output directory: {relative}')


def _check_project(project_dir: Path) -> None:
    """A project directory must be a real directory, so writes stay inside the output."""
    if project_dir.is_symlink():
        raise OutputDirectoryError(f'{project_dir} is a symbolic link; refusing to write into it')
    if project_dir.exists() and not project_dir.is_dir():
        raise OutputDirectoryError(f'{project_dir} exists but is not a directory')


def _check_flat_layout(output_dir: Path, service: ServiceOutput) -> None:
    """Refuse output from the layout that kept both packages directly in `output_dir`.

    Writing the project layout beside it would leave two copies of the client code,
    with edits in the old one silently ignored.
    """
    for leftover in (output_dir / service.package / 'main.py', output_dir / service.generated_package):
        if leftover.exists() or leftover.is_symlink():
            raise OutputDirectoryError(
                f'{leftover} is from the flat output layout; generate into a new directory '
                f'and move your client code to {output_dir / service.project / service.package}'
            )


def _check_manifest(project_dir: Path, service: ServiceOutput) -> None:
    """An existing pyproject.toml must still list every dependency generated code needs.

    The file is the user's, so it is only read: never followed through a symbolic
    link, and never more than `MAX_MANIFEST_BYTES`.
    """
    required = service.client_files.get(MANIFEST)
    path = project_dir / MANIFEST
    if required is None or not (path.exists() or path.is_symlink()):
        return
    try:
        existing = _read_user_file(path)
        missing = missing_dependencies(required=required, existing=existing)
    except (OSError, ManifestError) as error:
        raise ProjectManifestError(f'cannot check {path}: {error}') from error
    if missing:
        raise ProjectManifestError(
            f'{path} no longer lists dependencies the generated code needs: '
            f'{", ".join(str(dependency) for dependency in missing)}'
        )


def _read_user_file(path: Path) -> str:
    descriptor = os.open(path, os.O_RDONLY | os.O_NOFOLLOW)
    with os.fdopen(descriptor, 'rb') as handle:
        data = handle.read(MAX_MANIFEST_BYTES + 1)
    if len(data) > MAX_MANIFEST_BYTES:
        raise ManifestError(f'larger than {MAX_MANIFEST_BYTES} bytes')
    try:
        return data.decode('utf-8')
    except UnicodeDecodeError as error:
        raise ManifestError(f'not valid UTF-8 at byte {error.start}') from error


def _check_replaceable(target: Path) -> None:
    """Only a real directory carrying the generator's marker may be replaced."""
    if target.is_symlink():
        raise OutputDirectoryError(f'{target} is a symbolic link; refusing to replace it')
    if not target.exists():
        return
    if not target.is_dir() or not (target / MARKER_FILE).is_file():
        raise OutputDirectoryError(
            f'{target} exists but was not generated by microservice-generator; refusing to replace it'
        )


def _write_new(root: Path, files: dict[PurePosixPath, str]) -> None:
    for relative, content in sorted(files.items()):
        target = root.joinpath(*relative.parts)
        target.parent.mkdir(parents=True, exist_ok=True)
        with target.open('x', encoding='utf-8', newline='\n') as handle:
            handle.write(content)


def _replace_generated(parent: Path, name: str, files: dict[PurePosixPath, str]) -> None:
    """Stage the package beside its target, then swap it in with two renames.

    If the second rename fails, the previous package is moved back, so the target
    is never left missing or half-written.
    """
    target = parent / name
    staging = Path(tempfile.mkdtemp(prefix=f'.{name}-new-', dir=parent))
    retired = None
    try:
        _write_new(staging, files)
        if target.exists():
            retired = parent / f'.{name}-old-{secrets.token_hex(4)}'
            os.rename(target, retired)
        try:
            os.rename(staging, target)
        except OSError:
            if retired is not None:
                os.rename(retired, target)
                retired = None
            raise
    finally:
        shutil.rmtree(staging, ignore_errors=True)
    if retired is not None:
        shutil.rmtree(retired)


def _create_missing(parent: Path, files: dict[PurePosixPath, str]) -> list[PurePosixPath]:
    root = parent.resolve()
    created = []
    for relative, content in sorted(files.items()):
        target = parent.joinpath(*relative.parts)
        target.parent.mkdir(parents=True, exist_ok=True)
        if not target.parent.resolve().is_relative_to(root):
            raise OutputDirectoryError(f'{target.parent} resolves outside {parent}; refusing to write')
        try:
            # 'x' (O_CREAT | O_EXCL) fails on any existing entry, including a symbolic
            # link, so an existing client file is never followed or overwritten.
            with target.open('x', encoding='utf-8', newline='\n') as handle:
                handle.write(content)
        except FileExistsError:
            continue
        created.append(relative)
    return created
