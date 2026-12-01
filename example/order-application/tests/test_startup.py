"""Startup test for OrderApplication.

Created once by microservice-generator and never overwritten: this file is yours.
Importing `main` builds every implementation and the app, so a hand-written class
missing a method the model gained fails here with a `TypeError` naming it.
"""

import importlib

import fastapi
import pytest

# A syntactically valid URL; nothing here connects, so the host need not exist.
PLACEHOLDER_URL = 'postgresql+psycopg://startup-test@db.invalid/startup'


def test_app_builds_with_every_modelled_route(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv('ORDER_DATABASE_URL', PLACEHOLDER_URL)
    main = importlib.import_module('order_application.main')

    assert isinstance(main.app, fastapi.FastAPI)
    assert main.app.openapi()['paths'] is not None
