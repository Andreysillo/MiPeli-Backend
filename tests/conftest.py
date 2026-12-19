import pytest


class FakeColl:
    """Colección en memoria con lo que usa get_or_fetch (find_one y replace_one)."""

    def __init__(self):
        self.docs = {}

    async def find_one(self, q):
        return self.docs.get(q["_id"])

    async def replace_one(self, q, doc, upsert=False):
        self.docs[q["_id"]] = doc


@pytest.fixture
def cache():
    return FakeColl()
