"""Decision 54: example/ is current generator output and passes its own checks."""

import filecmp
import os
import shutil
import subprocess
import sys
from pathlib import Path

import pytest

from microservice_generator.layout import plan, plan_root_files
from microservice_generator.loader import load_system
from microservice_generator.writer import write_output

REPOSITORY = Path(__file__).resolve().parents[2]
EXAMPLE = REPOSITORY / 'example'
PROJECT = EXAMPLE / 'order-application'
LOCAL_STATE = ('.venv', '__pycache__', '.ruff_cache', '.pytest_cache')


def _files(directory: Path) -> list[str]:
    return sorted(
        str(path.relative_to(directory))
        for path in directory.rglob('*')
        if path.is_file() and not set(path.relative_to(directory).parts) & set(LOCAL_STATE)
    )


def test_example_matches_a_fresh_generation(tmp_path):
    regenerated = tmp_path / 'example'
    shutil.copytree(EXAMPLE, regenerated, ignore=shutil.ignore_patterns(*LOCAL_STATE))
    system = load_system((REPOSITORY / 'output' / 'system.yaml').read_text(encoding='utf-8'))

    write_output(regenerated, plan(system), plan_root_files(system))

    assert _files(regenerated) == _files(EXAMPLE)
    for relative in _files(EXAMPLE):
        assert filecmp.cmp(EXAMPLE / relative, regenerated / relative, shallow=False), relative


@pytest.mark.parametrize(
    'command',
    [
        ('ruff', 'check', '--no-cache', '.'),
        ('ruff', 'format', '--check', '--no-cache', '.'),
        ('ty', 'check', '--python', sys.prefix, '.'),
        ('pytest', '-q', '-p', 'no:cacheprovider'),
    ],
)
def test_example_passes_its_own_checks(command):
    result = subprocess.run(
        [sys.executable, '-m', *command],
        cwd=PROJECT,
        capture_output=True,
        text=True,
        timeout=300,
        env={**os.environ, 'PYTHONDONTWRITEBYTECODE': '1'},
    )

    assert result.returncode == 0, result.stdout + result.stderr
