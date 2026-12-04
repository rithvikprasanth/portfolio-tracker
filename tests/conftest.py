"""Shared pytest fixtures."""
import os

import pytest
from sqlalchemy.exc import OperationalError

from pipeline.db import get_engine
from pipeline.init_db import init_db


@pytest.fixture
def db():
    """A freshly rebuilt TEST database for each test. Skips if MySQL isn't set up yet."""
    test_name = os.getenv("DB_NAME_TEST", "portfolio_tracker_test")
    if test_name == os.getenv("DB_NAME", "portfolio_tracker"):
        pytest.fail("DB_NAME_TEST must not be your real database: tests wipe it.")
    try:
        engine = get_engine(test_name)
        init_db(engine)
    except (RuntimeError, OperationalError) as error:
        pytest.skip(f"Test database not available: {error}")
    yield engine
    engine.dispose()
