"""Decision 54: example/ passes its own ruff and ty checks."""

import os
import subprocess
import sys
from pathlib import Path

import pytest

REPOSITORY = Path(__file__).resolve().parents[2]
EXAMPLE = REPOSITORY / 'example'
PROJECT = EXAMPLE / 'order-application'


@pytest.mark.parametrize(
    'command',
    [
        ('ruff', 'check', '--no-cache', '.'),
        ('ruff', 'format', '--check', '--no-cache', '.'),
        ('ty', 'check', '--python', sys.prefix, '.'),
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
