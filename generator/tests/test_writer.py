from pathlib import PurePosixPath

import pytest

from microservice_generator.layout import MARKER_FILE, ServiceOutput
from microservice_generator.writer import OutputDirectoryError, write_output

MARKER = {PurePosixPath(MARKER_FILE): ''}


def _service(generated=None, client=None) -> ServiceOutput:
    return ServiceOutput('svc_generated', {**MARKER, **(generated or {})}, client or {})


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

    assert (output / 'svc_generated' / 'old.py').read_text(encoding='utf-8') == 'old'
    assert sorted(path.name for path in output.iterdir()) == ['svc_generated']


def test_does_not_follow_a_symlinked_client_file(tmp_path):
    output = tmp_path / 'out'
    (output / 'svc').mkdir(parents=True)
    victim = tmp_path / 'victim.txt'
    victim.write_text('untouched', encoding='utf-8')
    (output / 'svc' / 'main.py').symlink_to(victim)

    created = write_output(output, [_service(client={PurePosixPath('svc/main.py'): 'payload'})])

    assert created == []
    assert victim.read_text(encoding='utf-8') == 'untouched'


def test_refuses_a_client_directory_that_resolves_outside(tmp_path):
    output = tmp_path / 'out'
    output.mkdir()
    elsewhere = tmp_path / 'elsewhere'
    elsewhere.mkdir()
    (output / 'svc').symlink_to(elsewhere)

    with pytest.raises(OutputDirectoryError, match='resolves outside'):
        write_output(output, [_service(client={PurePosixPath('svc/main.py'): 'payload'})])

    assert list(elsewhere.iterdir()) == []
