import pytest

from microservice_generator.qualified import join, split


@pytest.mark.parametrize(
    ('text', 'segments'),
    [
        ('A.B', ('A', 'B')),
        ('A.B.c', ('A', 'B', 'c')),
        ('orders\\.v2.Order', ('orders.v2', 'Order')),
        ('a\\\\b.C', ('a\\b', 'C')),
        ('single', ('single',)),
    ],
)
def test_split_and_join_round_trip(text, segments):
    assert split(text) == segments
    assert join(*segments) == text


@pytest.mark.parametrize('text', ['', '.', 'A.', '.B', 'A..B', 'A\\', 'A\\x.B'])
def test_split_rejects_malformed_names(text):
    assert split(text) is None
