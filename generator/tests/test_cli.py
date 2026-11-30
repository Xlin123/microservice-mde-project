import filecmp

import pytest
from conftest import dump

from microservice_generator.cli import main
from microservice_generator.layout import SUBPACKAGES


def _run(*argv: str) -> int:
    try:
        return main(list(argv))
    except SystemExit as exit_:
        return exit_.code


def _tree(directory) -> list[str]:
    return sorted(str(path.relative_to(directory)) for path in directory.rglob('*'))


def test_generates_one_package_per_application(shop_path, tmp_path):
    output = tmp_path / 'out'

    assert _run(str(shop_path), str(output)) == 0

    assert [path.name for path in output.iterdir()] == ['order_service']
    service = output / 'order_service'
    assert (service / '__init__.py').is_file()
    for subpackage in SUBPACKAGES:
        assert (service / subpackage / '__init__.py').is_file()


def test_generates_into_an_existing_empty_directory(shop_path, tmp_path):
    output = tmp_path / 'out'
    output.mkdir()

    assert _run(str(shop_path), str(output)) == 0
    assert (output / 'order_service' / '__init__.py').is_file()


def test_output_is_deterministic(shop_path, tmp_path):
    first, second = tmp_path / 'first', tmp_path / 'second'

    assert _run(str(shop_path), str(first)) == 0
    assert _run(str(shop_path), str(second)) == 0

    assert _tree(first) == _tree(second)
    for relative in _tree(first):
        if (first / relative).is_file():
            assert filecmp.cmp(first / relative, second / relative, shallow=False), relative


def test_missing_ir_file(tmp_path, capsys):
    output = tmp_path / 'out'

    assert _run(str(tmp_path / 'missing.yaml'), str(output)) == 1

    assert 'missing.yaml' in capsys.readouterr().err
    assert not output.exists()


def test_invalid_ir_writes_nothing(shop, tmp_path, capsys):
    shop['classes']['orders_router']['prefix'] = '/orders/'
    ir = tmp_path / 'bad.yaml'
    ir.write_text(dump(shop), encoding='utf-8')
    output = tmp_path / 'out'

    assert _run(str(ir), str(output)) == 1

    assert 'classes.orders_router.prefix' in capsys.readouterr().err
    assert not output.exists()
    assert _tree(tmp_path) == ['bad.yaml']


def test_non_utf8_ir(tmp_path, capsys):
    ir = tmp_path / 'bad.yaml'
    ir.write_bytes(b'version: "\xff"\n')

    assert _run(str(ir), str(tmp_path / 'out')) == 1
    assert 'UTF-8' in capsys.readouterr().err


@pytest.mark.parametrize('name', ['../escape', '/etc/passwd'])
def test_escaping_container_names_write_nothing(shop, tmp_path, name):
    shop['containers']['order_service']['name'] = name
    ir = tmp_path / 'bad.yaml'
    ir.write_text(dump(shop), encoding='utf-8')

    assert _run(str(ir), str(tmp_path / 'nested' / 'out')) == 1
    assert _tree(tmp_path) == ['bad.yaml']


def test_refuses_non_empty_output_directory(shop_path, tmp_path, capsys):
    output = tmp_path / 'out'
    output.mkdir()
    keep = output / 'keep.txt'
    keep.write_text('mine', encoding='utf-8')

    assert _run(str(shop_path), str(output)) == 1

    assert 'not an empty directory' in capsys.readouterr().err
    assert _tree(output) == ['keep.txt']
    assert keep.read_text(encoding='utf-8') == 'mine'
