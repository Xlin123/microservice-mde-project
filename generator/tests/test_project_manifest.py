"""Each project's scaffolded pyproject.toml declares, and checks with, known versions.

Ranges must start at the version `generator/uv.lock` tests against and admit it, so
the generated services run on what the generator was tested with.
"""

import asyncio
import re
import subprocess
import sys
import tomllib
from pathlib import Path

import pytest
from conftest import PROJECT

from microservice_generator.base.runtime import errors

GENERATOR_DIR = Path(__file__).resolve().parents[1]
RUNTIME = {'fastapi', 'psycopg', 'pydantic', 'sqlalchemy', 'uvicorn'}
DEV = {'pytest', 'ruff', 'ty'}
# name[extras]>=lower,<upper, the only form the template uses.
REQUIREMENT = re.compile(r'(?P<name>[a-z0-9-]+)(?:\[[a-z0-9,-]+\])?>=(?P<lower>[0-9.]+),<(?P<upper>[0-9.]+)')


def _manifest(project: Path) -> dict:
    return tomllib.loads((project / 'pyproject.toml').read_text(encoding='utf-8'))


def _requirements(entries: list[str]) -> dict[str, tuple[str, str]]:
    parsed = {}
    for entry in entries:
        match = REQUIREMENT.fullmatch(entry)
        assert match, f'{entry!r} is not of the form name>=lower,<upper'
        parsed[match['name']] = (match['lower'], match['upper'])
    return parsed


def _locked_versions() -> dict[str, str]:
    lock = tomllib.loads((GENERATOR_DIR / 'uv.lock').read_text(encoding='utf-8'))
    return {package['name']: package['version'] for package in lock['package']}


def _version(text: str) -> tuple[int, ...]:
    return tuple(int(part) for part in text.split('.'))


def _run_in(project: Path, *command: str) -> subprocess.CompletedProcess:
    return subprocess.run(
        [sys.executable, '-m', *command], cwd=project, capture_output=True, text=True, timeout=300
    )


def test_manifest_names_the_project_and_is_not_installed(generate, shop):
    manifest = _manifest(generate(shop))

    assert manifest['project']['name'] == PROJECT
    assert manifest['project']['requires-python'] == '>=3.13'
    assert manifest['tool']['uv']['package'] is False


def test_manifest_lists_exactly_the_runtime_and_dev_dependencies(generate, shop):
    manifest = _manifest(generate(shop))

    assert set(_requirements(manifest['project']['dependencies'])) == RUNTIME
    assert set(_requirements(manifest['dependency-groups']['dev'])) == DEV


def test_every_range_starts_at_and_admits_the_version_the_generator_tests(generate, shop):
    manifest = _manifest(generate(shop))
    locked = _locked_versions()
    ranges = {
        **_requirements(manifest['project']['dependencies']),
        **_requirements(manifest['dependency-groups']['dev']),
    }

    for name, (lower, upper) in ranges.items():
        assert name in locked, f'{name} is not in generator/uv.lock, so no test exercises it'
        assert lower == locked[name], f'{name}: range starts at {lower}, generator tests {locked[name]}'
        assert _version(locked[name]) < _version(upper), f'{name}: <{upper} excludes {locked[name]}'


def test_manifest_line_length_matches_the_generator(generate, shop):
    generator = tomllib.loads((GENERATOR_DIR / 'pyproject.toml').read_text(encoding='utf-8'))

    manifest = _manifest(generate(shop))

    assert manifest['tool']['ruff']['line-length'] == generator['tool']['ruff']['line-length']


def test_manifest_is_scaffolded_once(generate, shop):
    project = generate(shop)
    manifest = project / 'pyproject.toml'
    edited = manifest.read_text(encoding='utf-8').replace('version = "0.1.0"', 'version = "2.0.0"')
    manifest.write_text(edited, encoding='utf-8')

    generate(shop)

    assert manifest.read_text(encoding='utf-8') == edited


def test_generated_package_imports_form_their_own_isort_section(generate, shop):
    isort = _manifest(generate(shop))['tool']['ruff']['lint']['isort']

    assert isort['sections'] == {'generated': ['order_service_generated']}
    assert isort['section-order'].index('third-party') < isort['section-order'].index('generated')
    assert isort['section-order'].index('generated') < isort['section-order'].index('first-party')


@pytest.mark.parametrize(
    'command', [('ruff', 'check', '--no-cache'), ('ruff', 'format', '--check', '--no-cache')]
)
def test_generated_and_client_code_pass_ruff_with_the_projects_own_configuration(generate, shop, command):
    result = _run_in(generate(shop), *command, '.')

    assert result.returncode == 0, result.stdout + result.stderr


def test_generated_and_client_code_pass_ty(generate, shop):
    result = _run_in(generate(shop), 'ty', 'check', '--python', sys.prefix, '.')

    assert result.returncode == 0, result.stdout + result.stderr


def test_not_implemented_handler_reraises_other_exceptions():
    error = ValueError('not ours')

    with pytest.raises(ValueError, match='not ours'):
        asyncio.run(errors._not_implemented(None, error))
