import pytest

from app.cache import MemoryCache as FakeColl


@pytest.fixture
def cache():
    return FakeColl()
