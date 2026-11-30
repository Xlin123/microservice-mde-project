"""Write generated files into an output directory, all or nothing.

Example:
    write_tree(Path('out'), {PurePosixPath('order_service/__init__.py'): ''})
"""

import os
import shutil
import tempfile
from pathlib import Path, PurePosixPath


class OutputDirectoryError(Exception):
    """The output directory cannot be used."""


def write_tree(output_dir: Path, files: dict[PurePosixPath, str]) -> None:
    """Create `output_dir` containing exactly `files`.

    `output_dir` must not exist or must be an empty directory; existing content is
    never overwritten. Files are staged in a sibling temporary directory and moved
    into place with one rename, so a failure leaves `output_dir` untouched.
    """
    for relative in files:
        _check_relative(relative)
    if output_dir.exists() and (not output_dir.is_dir() or any(output_dir.iterdir())):
        raise OutputDirectoryError(f'{output_dir} already exists and is not an empty directory')
    output_dir.parent.mkdir(parents=True, exist_ok=True)
    staging = Path(tempfile.mkdtemp(prefix=f'.{output_dir.name}-', dir=output_dir.parent))
    try:
        for relative, content in sorted(files.items()):
            target = staging.joinpath(*relative.parts)
            target.parent.mkdir(parents=True, exist_ok=True)
            with target.open('x', encoding='utf-8', newline='\n') as handle:
                handle.write(content)
        # rename(2) atomically replaces an empty directory and fails on a non-empty one,
        # so a directory filled after the check above is still not overwritten.
        os.rename(staging, output_dir)
    except BaseException:
        shutil.rmtree(staging, ignore_errors=True)
        raise


def _check_relative(relative: PurePosixPath) -> None:
    if (
        relative.is_absolute()
        or not relative.parts
        or any(part in ('', '.', '..') for part in relative.parts)
    ):
        raise ValueError(f'refusing to write outside the output directory: {relative}')
