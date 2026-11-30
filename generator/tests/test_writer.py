from pathlib import PurePosixPath

import pytest

from microservice_generator.writer import write_tree


@pytest.mark.parametrize('relative', ['../escape.py', '/abs.py', 'a/../../b.py', '.'])
def test_refuses_paths_outside_the_output_directory(tmp_path, relative):
    with pytest.raises(ValueError, match='outside the output directory'):
        write_tree(tmp_path / 'out', {PurePosixPath(relative): ''})
    assert list(tmp_path.iterdir()) == []


def test_failure_leaves_no_staging_directory(tmp_path):
    files = {PurePosixPath('a.py'): 'ok', PurePosixPath('a.py/b.py'): 'clash'}

    with pytest.raises(OSError):
        write_tree(tmp_path / 'out', files)

    assert list(tmp_path.iterdir()) == []
