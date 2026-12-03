"""
Tests for tasks and purchase order API endpoints.
"""
import pytest


@pytest.fixture
def backlog_item_id(client):
    """ID of a backlog item that has no purchase order yet."""
    items = client.get("/api/backlog").json()
    assert len(items) > 0
    return items[0]["id"]


def po_payload(backlog_item_id, **overrides):
    """Valid purchase order request body, with optional field overrides."""
    payload = {
        "backlog_item_id": backlog_item_id,
        "supplier_name": "Acme Supply Co",
        "quantity": 350,
        "unit_cost": 12.5,
        "expected_delivery_date": "2025-12-01",
        "notes": "Rush order",
    }
    payload.update(overrides)
    return payload


@pytest.mark.usefixtures("clean_state")
class TestTasksEndpoints:
    """Test suite for task endpoints."""

    def test_get_tasks_initially_empty(self, client):
        """Test that the tasks list starts empty (mock tasks live in the client)."""
        response = client.get("/api/tasks")
        assert response.status_code == 200
        assert response.json() == []

    def test_create_task(self, client):
        """Test creating a task returns it as pending with a generated id."""
        response = client.post(
            "/api/tasks",
            json={"title": "  Review stock  ", "priority": "high", "dueDate": "2025-10-08"},
        )
        assert response.status_code == 201

        task = response.json()
        assert task["title"] == "Review stock"  # whitespace trimmed
        assert task["priority"] == "high"
        assert task["dueDate"] == "2025-10-08"
        assert task["status"] == "pending"
        assert isinstance(task["id"], int)

    def test_created_task_id_avoids_mock_task_ids(self, client):
        """Test API task ids start at 1000 so they never collide with client mock ids."""
        task = client.post("/api/tasks", json={"title": "A", "dueDate": "2025-10-08"}).json()
        assert task["id"] >= 1000

    def test_create_task_defaults_priority(self, client):
        """Test priority defaults to medium when omitted."""
        task = client.post("/api/tasks", json={"title": "A", "dueDate": "2025-10-08"}).json()
        assert task["priority"] == "medium"

    def test_create_task_blank_title(self, client):
        """Test a blank title is rejected."""
        response = client.post("/api/tasks", json={"title": "   ", "dueDate": "2025-10-08"})
        assert response.status_code == 400
        assert "detail" in response.json()

    def test_create_task_missing_due_date(self, client):
        """Test a missing required field is a validation error."""
        response = client.post("/api/tasks", json={"title": "A"})
        assert response.status_code == 422

    def test_tasks_listed_newest_first(self, client):
        """Test the newest task is returned first."""
        client.post("/api/tasks", json={"title": "First", "dueDate": "2025-10-08"})
        client.post("/api/tasks", json={"title": "Second", "dueDate": "2025-10-08"})

        titles = [t["title"] for t in client.get("/api/tasks").json()]
        assert titles == ["Second", "First"]

    def test_toggle_task(self, client):
        """Test toggling flips between pending and completed."""
        task_id = client.post("/api/tasks", json={"title": "A", "dueDate": "2025-10-08"}).json()["id"]

        response = client.patch(f"/api/tasks/{task_id}")
        assert response.status_code == 200
        assert response.json()["status"] == "completed"

        response = client.patch(f"/api/tasks/{task_id}")
        assert response.json()["status"] == "pending"

    def test_toggle_nonexistent_task(self, client):
        """Test toggling a task that doesn't exist."""
        response = client.patch("/api/tasks/999999")
        assert response.status_code == 404
        assert "not found" in response.json()["detail"].lower()

    def test_delete_task(self, client):
        """Test deleting a task removes it from the list."""
        task_id = client.post("/api/tasks", json={"title": "A", "dueDate": "2025-10-08"}).json()["id"]

        response = client.delete(f"/api/tasks/{task_id}")
        assert response.status_code == 200
        assert client.get("/api/tasks").json() == []

    def test_delete_nonexistent_task(self, client):
        """Test deleting a task that doesn't exist."""
        response = client.delete("/api/tasks/999999")
        assert response.status_code == 404
        assert "not found" in response.json()["detail"].lower()


@pytest.mark.usefixtures("clean_state")
class TestPurchaseOrderEndpoints:
    """Test suite for purchase order endpoints."""

    def test_create_purchase_order(self, client, backlog_item_id):
        """Test creating a purchase order returns the full PO."""
        response = client.post("/api/purchase-orders", json=po_payload(backlog_item_id))
        assert response.status_code == 201

        po = response.json()
        assert po["id"].startswith("PO-")
        assert po["backlog_item_id"] == backlog_item_id
        assert po["supplier_name"] == "Acme Supply Co"
        assert po["quantity"] == 350
        assert po["unit_cost"] == 12.5
        assert po["expected_delivery_date"] == "2025-12-01"
        assert po["status"] == "pending"
        assert po["notes"] == "Rush order"
        # ISO 8601 date (YYYY-MM-DD)
        assert len(po["created_date"]) == 10 and po["created_date"].count("-") == 2

    def test_created_purchase_order_is_listed(self, client, backlog_item_id):
        """Test a created PO appears in the PO list."""
        po = client.post("/api/purchase-orders", json=po_payload(backlog_item_id)).json()

        listed = client.get("/api/purchase-orders").json()
        assert [p["id"] for p in listed] == [po["id"]]

    def test_backlog_reflects_purchase_order(self, client, backlog_item_id):
        """Test the backlog marks the item with its PO so the dashboard shows View PO."""
        po = client.post("/api/purchase-orders", json=po_payload(backlog_item_id)).json()

        item = next(i for i in client.get("/api/backlog").json() if i["id"] == backlog_item_id)
        assert item["has_purchase_order"] is True
        assert item["purchase_order_id"] == po["id"]
        assert item["purchase_order"]["supplier_name"] == "Acme Supply Co"

    def test_backlog_without_purchase_order(self, client):
        """Test backlog items without a PO have no PO fields set."""
        for item in client.get("/api/backlog").json():
            assert item["has_purchase_order"] is False
            assert item["purchase_order_id"] is None
            assert item["purchase_order"] is None

    def test_create_purchase_order_unknown_backlog_item(self, client):
        """Test creating a PO for a nonexistent backlog item."""
        response = client.post("/api/purchase-orders", json=po_payload("nonexistent-999"))
        assert response.status_code == 404
        assert "not found" in response.json()["detail"].lower()

    def test_create_duplicate_purchase_order(self, client, backlog_item_id):
        """Test only one PO is allowed per backlog item."""
        client.post("/api/purchase-orders", json=po_payload(backlog_item_id))

        response = client.post("/api/purchase-orders", json=po_payload(backlog_item_id))
        assert response.status_code == 400
        assert "already exists" in response.json()["detail"].lower()

    @pytest.mark.parametrize("field,value", [("quantity", 0), ("quantity", -5), ("unit_cost", 0), ("unit_cost", -1.5)])
    def test_create_purchase_order_rejects_non_positive_values(self, client, backlog_item_id, field, value):
        """Test quantity and unit cost must be greater than zero."""
        response = client.post("/api/purchase-orders", json=po_payload(backlog_item_id, **{field: value}))
        assert response.status_code == 400
        assert "detail" in response.json()

    def test_create_purchase_order_missing_field(self, client, backlog_item_id):
        """Test a missing required field is a validation error."""
        payload = po_payload(backlog_item_id)
        del payload["supplier_name"]

        response = client.post("/api/purchase-orders", json=payload)
        assert response.status_code == 422
