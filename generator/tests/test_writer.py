from pathlib import PurePosixPath

import pytest

from microservice_generator.layout import MARKER_FILE, ServiceOutput
from microservice_generator.writer import OutputDirectoryError, write_output

MARKER = {PurePosixPath(MARKER_FILE): ''}


def _service(generated=None, client=None) -> ServiceOutput:
    return ServiceOutput('my-svc', 'my_svc', {**MARKER, **(generated or {})}, client or {})


@pytest.mark.parametrize('relative', ['../escape.py', '/abs.py', 'a/../../b.py', '.'])
def test_refuses_paths_outside_the_output_directory(tmp_path, relative):
    with pytest.raises(ValueError, match='outside the output directory'):
        write_output(tmp_path / 'out', [_service(client={PurePosixPath(relative): ''})])
    assert list(tmp_path.iterdir()) == []


def test_failed_regeneration_keeps_the_previous_package(tmp_path):
    output = tmp_path / 'out'
    write_output(output, [_service({PurePosixPath('old.py'): 'old'})])
    clashing = {PurePosixPath('a.py'): 'ok', PurePosixPath('a.py/b.py'): 'clash'}

    with pytest.raises(OSError):
        write_output(output, [_service(clashing)])

    assert (output / 'my-svc' / 'my_svc_generated' / 'old.py').read_text(encoding='utf-8') == 'old'
    assert sorted(path.name for path in output.iterdir()) == ['my-svc']
    assert sorted(path.name for path in (output / 'my-svc').iterdir()) == ['my_svc_generated']


def test_does_not_follow_a_symlinked_client_file(tmp_path):
    output = tmp_path / 'out'
    (output / 'my-svc' / 'my_svc').mkdir(parents=True)
    victim = tmp_path / 'victim.txt'
    victim.write_text('untouched', encoding='utf-8')
    (output / 'my-svc' / 'my_svc' / 'main.py').symlink_to(victim)

    created = write_output(output, [_service(client={PurePosixPath('my_svc/main.py'): 'payload'})])

    assert created == []
    assert victim.read_text(encoding='utf-8') == 'untouched'


def test_refuses_a_client_directory_that_resolves_outside(tmp_path):
    output = tmp_path / 'out'
    (output / 'my-svc').mkdir(parents=True)
    elsewhere = tmp_path / 'elsewhere'
    elsewhere.mkdir()
    (output / 'my-svc' / 'my_svc').symlink_to(elsewhere)

    with pytest.raises(OutputDirectoryError, match='resolves outside'):
        write_output(output, [_service(client={PurePosixPath('my_svc/main.py'): 'payload'})])

    assert list(elsewhere.iterdir()) == []


def test_created_client_paths_are_relative_to_the_output_directory(tmp_path):
    output = tmp_path / 'out'

    created = write_output(output, [_service(client={PurePosixPath('my_svc/main.py'): 'app'})])

    assert created == [PurePosixPath('my-svc/my_svc/main.py')]
    assert (output / 'my-svc' / 'my_svc' / 'main.py').read_text(encoding='utf-8') == 'app'


def test_refuses_a_symlinked_project_directory(tmp_path):
    output = tmp_path / 'out'
    output.mkdir()
    elsewhere = tmp_path / 'elsewhere'
    elsewhere.mkdir()
    (output / 'my-svc').symlink_to(elsewhere)

    with pytest.raises(OutputDirectoryError, match='my-svc is a symbolic link'):
        write_output(output, [_service(client={PurePosixPath('my_svc/main.py'): 'payload'})])

    assert list(elsewhere.iterdir()) == []


def test_refuses_a_project_path_that_is_a_file(tmp_path):
    output = tmp_path / 'out'
    output.mkdir()
    (output / 'my-svc').write_text('not a directory', encoding='utf-8')

    with pytest.raises(OutputDirectoryError, match='my-svc exists but is not a directory'):
        write_output(output, [_service()])

    assert (output / 'my-svc').read_text(encoding='utf-8') == 'not a directory'


@pytest.mark.parametrize('leftover', ['my_svc/main.py', 'my_svc_generated/__init__.py'])
def test_refuses_output_from_the_flat_layout(tmp_path, leftover):
    output = tmp_path / 'out'
    (output / leftover).parent.mkdir(parents=True)
    (output / leftover).write_text('# old layout', encoding='utf-8')
    before = sorted(str(path.relative_to(output)) for path in output.rglob('*'))

    with pytest.raises(
        OutputDirectoryError, match='flat output layout.*move your client code to .*my-svc/my_svc'
    ):
        write_output(output, [_service(client={PurePosixPath('my_svc/main.py'): 'new'})])

    assert sorted(str(path.relative_to(output)) for path in output.rglob('*')) == before
