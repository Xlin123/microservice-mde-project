"""The generator refuses to regenerate into a project whose pyproject.toml drifted."""

import pytest
from conftest import dump

from microservice_generator.layout import plan
from microservice_generator.loader import load_system
from microservice_generator.manifest import ManifestError, MissingDependency, missing_dependencies
from microservice_generator.writer import MAX_MANIFEST_BYTES, ProjectManifestError, write_output

REQUIRED = """
[project]
dependencies = ["fastapi>=0.165.0,<0.166", "psycopg[binary]>=3.3.9,<4"]
[dependency-groups]
dev = ["ty>=1.0.0,<1.1"]
"""


def test_nothing_is_missing_when_every_name_is_listed():
    existing = REQUIRED.replace('[project]', '[project]\nname = "x"')

    assert missing_dependencies(required=REQUIRED, existing=existing) == ()


def test_names_compare_after_normalisation_and_ignore_versions_and_extras():
    existing = """
[project]
dependencies = ["FastAPI==0.200", "psycopg"]
[dependency-groups]
dev = ["TY"]
"""

    assert missing_dependencies(required=REQUIRED, existing=existing) == ()


def test_reports_each_missing_name_with_its_group():
    existing = """
[project]
dependencies = ["fastapi"]
"""

    assert missing_dependencies(required=REQUIRED, existing=existing) == (
        MissingDependency('dependencies', 'psycopg'),
        MissingDependency('dev', 'ty'),
    )


def test_a_runtime_dependency_listed_only_in_the_dev_group_is_missing():
    existing = """
[project]
dependencies = ["fastapi"]
[dependency-groups]
dev = ["psycopg", "ty"]
"""

    assert missing_dependencies(required=REQUIRED, existing=existing) == (
        MissingDependency('dependencies', 'psycopg'),
    )


def test_group_includes_are_not_names():
    existing = """
[project]
dependencies = ["fastapi", "psycopg"]
[dependency-groups]
lint = ["ty"]
dev = [{include-group = "lint"}]
"""

    assert missing_dependencies(required=REQUIRED, existing=existing) == (MissingDependency('dev', 'ty'),)


@pytest.mark.parametrize(
    ('existing', 'message'),
    [
        ('[project', 'not valid TOML'),
        ('[project]\ndependencies = "fastapi"', 'project.dependencies must be a list'),
        ('[project]\ndependencies = [">=1"]', 'requirement without a name'),
    ],
)
def test_malformed_manifests_are_errors(existing, message):
    with pytest.raises(ManifestError, match=message):
        missing_dependencies(required=REQUIRED, existing=existing)


def _project(tmp_path, shop):
    output = tmp_path / 'out'
    write_output(output, plan(load_system(dump(shop))))
    return output, output / 'order-service'


def _snapshot(directory) -> dict[str, bytes]:
    return {
        str(path.relative_to(directory)): path.read_bytes() for path in directory.rglob('*') if path.is_file()
    }


def test_regeneration_fails_naming_a_removed_dependency_and_writes_nothing(tmp_path, shop):
    output, project = _project(tmp_path, shop)
    manifest = project / 'pyproject.toml'
    manifest.write_text(manifest.read_text(encoding='utf-8').replace('    "uvicorn>=0.54.0,<0.55",\n', ''))
    before = _snapshot(output)

    with pytest.raises(ProjectManifestError, match=r'no longer lists .*: uvicorn \(dependencies\)'):
        write_output(output, plan(load_system(dump(shop))))

    assert _snapshot(output) == before


def test_regeneration_keeps_dependencies_the_user_added(tmp_path, shop):
    output, project = _project(tmp_path, shop)
    manifest = project / 'pyproject.toml'
    edited = manifest.read_text(encoding='utf-8').replace(
        'dependencies = [\n', 'dependencies = [\n    "httpx>=0.29.0,<0.30",\n'
    )
    manifest.write_text(edited, encoding='utf-8')

    write_output(output, plan(load_system(dump(shop))))

    assert manifest.read_text(encoding='utf-8') == edited


def test_regeneration_fails_on_a_malformed_manifest_naming_its_path(tmp_path, shop):
    output, project = _project(tmp_path, shop)
    (project / 'pyproject.toml').write_text('[project', encoding='utf-8')

    with pytest.raises(
        ProjectManifestError, match=r'cannot check .*order-service/pyproject\.toml: not valid TOML'
    ):
        write_output(output, plan(load_system(dump(shop))))


def test_regeneration_does_not_follow_a_symlinked_manifest(tmp_path, shop):
    output, project = _project(tmp_path, shop)
    elsewhere = tmp_path / 'elsewhere.toml'
    elsewhere.write_text((project / 'pyproject.toml').read_text(encoding='utf-8'), encoding='utf-8')
    (project / 'pyproject.toml').unlink()
    (project / 'pyproject.toml').symlink_to(elsewhere)

    with pytest.raises(ProjectManifestError, match='cannot check'):
        write_output(output, plan(load_system(dump(shop))))


def test_regeneration_refuses_an_oversized_manifest(tmp_path, shop):
    output, project = _project(tmp_path, shop)
    (project / 'pyproject.toml').write_bytes(b'#' * (MAX_MANIFEST_BYTES + 1))

    with pytest.raises(ProjectManifestError, match='larger than'):
        write_output(output, plan(load_system(dump(shop))))
