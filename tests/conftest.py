import pytest

from markmanator.config import load_config
from markmanator.demo import synthetic_tables


@pytest.fixture(scope="session")
def config():
    return load_config()


@pytest.fixture()
def demo_tables():
    return synthetic_tables()
