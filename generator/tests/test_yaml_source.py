import pytest

from microservice_generator.errors import IRError
from microservice_generator.yaml_source import MAX_IR_BYTES, parse_yaml


def test_parses_plain_yaml():
    assert parse_yaml('a: [1, 2]\n') == {'a': [1, 2]}


def test_rejects_aliases():
    with pytest.raises(IRError, match='aliases'):
        parse_yaml('a: &x [1]\nb: *x\n')


def test_rejects_duplicate_keys():
    with pytest.raises(IRError, match="duplicate key 'a'") as raised:
        parse_yaml('a: 1\na: 2\n')
    assert raised.value.location == 'line 2, column 1'


def test_rejects_python_object_tags():
    with pytest.raises(IRError, match='malformed YAML'):
        parse_yaml('a: !!python/object/apply:os.system ["true"]\n')


def test_rejects_malformed_yaml_with_position():
    with pytest.raises(IRError, match='malformed YAML') as raised:
        parse_yaml('a: [1, 2\n')
    assert raised.value.location.startswith('line ')


def test_rejects_oversized_input():
    with pytest.raises(IRError, match='limit'):
        parse_yaml('#' * (MAX_IR_BYTES + 1))
