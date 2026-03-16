"""Memory items API tests — CRUD, filters, pagination."""

import pytest


class TestCreateMemoryItem:
    async def test_create_pinned_constraint(self, client):
        resp = await client.post("/v1/memory-items", json={
            "memory_type": "pinned_constraint",
            "key": "no_network",
            "value_json": {"text": "Sandbox must not have network access"},
        })
        assert resp.status_code == 201
        data = resp.json()
        assert data["memory_type"] == "pinned_constraint"
        assert data["key"] == "no_network"
        assert data["priority"] == 50

    async def test_create_project_fact(self, client):
        resp = await client.post("/v1/memory-items", json={
            "memory_type": "project_fact",
            "key": "python_version",
            "value_json": {"text": "Project uses Python 3.12"},
        })
        assert resp.status_code == 201

    async def test_reject_operational_lesson(self, client):
        resp = await client.post("/v1/memory-items", json={
            "memory_type": "operational_lesson",
            "key": "some_lesson",
            "value_json": {"text": "test"},
        })
        assert resp.status_code == 400
        assert "automatically" in resp.json()["detail"]

    async def test_reject_empty_key(self, client):
        resp = await client.post("/v1/memory-items", json={
            "memory_type": "pinned_constraint",
            "key": "",
            "value_json": {"text": "test"},
        })
        assert resp.status_code == 422

    async def test_reject_priority_zero(self, client):
        resp = await client.post("/v1/memory-items", json={
            "memory_type": "pinned_constraint",
            "key": "test",
            "value_json": {"text": "test"},
            "priority": 0,
        })
        assert resp.status_code == 422

    async def test_reject_priority_101(self, client):
        resp = await client.post("/v1/memory-items", json={
            "memory_type": "pinned_constraint",
            "key": "test",
            "value_json": {"text": "test"},
            "priority": 101,
        })
        assert resp.status_code == 422

    async def test_validate_value_json_pinned_constraint(self, client):
        resp = await client.post("/v1/memory-items", json={
            "memory_type": "pinned_constraint",
            "key": "test",
            "value_json": {"wrong_field": 123},
        })
        assert resp.status_code == 422

    async def test_validate_value_json_project_fact(self, client):
        resp = await client.post("/v1/memory-items", json={
            "memory_type": "project_fact",
            "key": "test",
            "value_json": {},
        })
        assert resp.status_code == 422


class TestListMemoryItems:
    async def _seed(self, client):
        items = [
            {"memory_type": "pinned_constraint", "key": "pin1", "value_json": {"text": "a"}, "is_pinned": True},
            {"memory_type": "pinned_constraint", "key": "pin2", "value_json": {"text": "b"}, "is_pinned": False},
            {"memory_type": "project_fact", "key": "fact1", "value_json": {"text": "c"}, "scope": "backend"},
            {"memory_type": "project_fact", "key": "fact2", "value_json": {"text": "d"}, "priority": 80},
        ]
        for item in items:
            resp = await client.post("/v1/memory-items", json=item)
            assert resp.status_code == 201

    async def test_list_all(self, client):
        await self._seed(client)
        resp = await client.get("/v1/memory-items")
        assert resp.status_code == 200
        data = resp.json()
        assert data["total"] >= 4
        assert "items" in data

    async def test_filter_by_memory_type(self, client):
        await self._seed(client)
        resp = await client.get("/v1/memory-items?memory_type=pinned_constraint")
        data = resp.json()
        for item in data["items"]:
            assert item["memory_type"] == "pinned_constraint"

    async def test_filter_by_is_pinned(self, client):
        await self._seed(client)
        resp = await client.get("/v1/memory-items?is_pinned=true")
        data = resp.json()
        for item in data["items"]:
            assert item["is_pinned"] is True

    async def test_filter_by_scope(self, client):
        await self._seed(client)
        resp = await client.get("/v1/memory-items?scope=backend")
        data = resp.json()
        for item in data["items"]:
            assert item["scope"] == "backend"

    async def test_pagination(self, client):
        await self._seed(client)
        r1 = await client.get("/v1/memory-items?limit=2&offset=0")
        r2 = await client.get("/v1/memory-items?limit=2&offset=2")
        d1, d2 = r1.json(), r2.json()
        assert len(d1["items"]) == 2
        assert d1["total"] == d2["total"]
        ids1 = {i["id"] for i in d1["items"]}
        ids2 = {i["id"] for i in d2["items"]}
        assert ids1.isdisjoint(ids2)

    async def test_offset_beyond_total(self, client):
        await self._seed(client)
        resp = await client.get("/v1/memory-items?offset=1000")
        data = resp.json()
        assert data["items"] == []
        assert data["total"] >= 4

    async def test_response_shape(self, client):
        await self._seed(client)
        resp = await client.get("/v1/memory-items?limit=1")
        data = resp.json()
        assert "items" in data
        assert "total" in data
        item = data["items"][0]
        for field in ("id", "memory_type", "scope", "key", "value_json",
                      "priority", "is_pinned", "created_at", "updated_at"):
            assert field in item
