import copy
from pathlib import Path

import pytest
import yaml

SHOP_PATH = Path(__file__).parent / 'fixtures' / 'shop.yaml'


@pytest.fixture
def shop_path() -> Path:
    return SHOP_PATH


@pytest.fixture
def shop() -> dict:
    """A fresh, mutable copy of the shop IR as plain data."""
    return copy.deepcopy(yaml.safe_load(SHOP_PATH.read_text(encoding='utf-8')))


def dump(data: dict) -> str:
    return yaml.safe_dump(data, sort_keys=False)
