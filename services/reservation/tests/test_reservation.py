"""预约服务单元测试"""

import pytest
from fastapi.testclient import TestClient
from src.main import app


@pytest.fixture
def client():
    return TestClient(app)


class TestHealthCheck:
    """健康检查测试"""

    def test_health(self, client):
        resp = client.get("/health")
        assert resp.status_code == 200
        data = resp.json()
        assert data["status"] == "UP"
        assert data["service"] == "reservation"

    def test_actuator_health(self, client):
        resp = client.get("/actuator/health")
        assert resp.status_code == 200
        assert resp.json()["status"] == "UP"


class TestCreateReservation:
    """创建预约测试"""

    def test_create_reservation_success(self, client):
        payload = {
            "storeId": "store-001",
            "tableSlotId": "slot-001",
            "date": "2026-06-15",
            "timeSlot": "10:00-12:00",
            "guestCount": 2,
            "idempotencyToken": "idem-test-001",
            "version": 1,
        }
        resp = client.post("/v1/reservations", json=payload)
        assert resp.status_code == 201
        data = resp.json()
        assert data["storeId"] == "store-001"
        assert data["status"] == "PENDING_PAYMENT"
        assert data["version"] == 2

    def test_create_reservation_idempotency(self, client):
        payload = {
            "storeId": "store-001",
            "tableSlotId": "slot-001",
            "date": "2026-06-15",
            "timeSlot": "10:00-12:00",
            "guestCount": 2,
            "idempotencyToken": "idem-dup-001",
            "version": 1,
        }
        resp1 = client.post("/v1/reservations", json=payload)
        assert resp1.status_code == 201

        resp2 = client.post("/v1/reservations", json=payload)
        assert resp2.status_code == 409


class TestGetReservation:
    """查询预约测试"""

    def test_get_reservation_not_found(self, client):
        resp = client.get("/v1/reservations/nonexistent-id")
        assert resp.status_code == 404

    def test_get_reservation_after_create(self, client):
        payload = {
            "storeId": "store-002",
            "tableSlotId": "slot-002",
            "date": "2026-06-16",
            "timeSlot": "14:00-16:00",
            "guestCount": 4,
            "idempotencyToken": "idem-get-001",
            "version": 1,
        }
        create_resp = client.post("/v1/reservations", json=payload)
        rid = create_resp.json()["reservationId"]

        get_resp = client.get(f"/v1/reservations/{rid}")
        assert get_resp.status_code == 200
        assert get_resp.json()["reservationId"] == rid


class TestUpdateReservationStatus:
    """状态机转换测试"""

    def _create_reservation(self, client, token_suffix):
        payload = {
            "storeId": "store-003",
            "tableSlotId": "slot-003",
            "date": "2026-06-17",
            "timeSlot": "18:00-20:00",
            "guestCount": 3,
            "idempotencyToken": f"idem-status-{token_suffix}",
            "version": 1,
        }
        resp = client.post("/v1/reservations", json=payload)
        return resp.json()["reservationId"]

    def test_confirm_from_pending(self, client):
        rid = self._create_reservation(client, "confirm")
        resp = client.patch(
            f"/v1/reservations/{rid}",
            json={"status": "CONFIRMED"},
        )
        assert resp.status_code == 200
        assert resp.json()["status"] == "CONFIRMED"

    def test_invalid_transition(self, client):
        rid = self._create_reservation(client, "invalid")
        resp = client.patch(
            f"/v1/reservations/{rid}",
            json={"status": "COMPLETED"},
        )
        assert resp.status_code == 409


class TestCancelReservation:
    """取消预约测试"""

    def test_cancel_pending_reservation(self, client):
        payload = {
            "storeId": "store-004",
            "tableSlotId": "slot-004",
            "date": "2026-06-18",
            "timeSlot": "10:00-12:00",
            "guestCount": 1,
            "idempotencyToken": "idem-cancel-001",
            "version": 1,
        }
        create_resp = client.post("/v1/reservations", json=payload)
        rid = create_resp.json()["reservationId"]

        cancel_resp = client.delete(f"/v1/reservations/{rid}")
        assert cancel_resp.status_code == 200
        assert cancel_resp.json()["status"] == "CANCELLED"


class TestCheckin:
    """核销测试"""

    def test_checkin_confirmed_reservation(self, client):
        payload = {
            "storeId": "store-005",
            "tableSlotId": "slot-005",
            "date": "2026-06-19",
            "timeSlot": "14:00-16:00",
            "guestCount": 2,
            "idempotencyToken": "idem-checkin-001",
            "version": 1,
        }
        create_resp = client.post("/v1/reservations", json=payload)
        rid = create_resp.json()["reservationId"]

        client.patch(f"/v1/reservations/{rid}", json={"status": "CONFIRMED"})

        checkin_resp = client.post(
            f"/v1/reservations/{rid}/checkin",
            json={"staffId": "staff-001", "storeId": "store-005"},
        )
        assert checkin_resp.status_code == 200
        assert checkin_resp.json()["status"] == "CHECKED_IN"


class TestTableSlotAvailability:
    """桌位可用性查询测试"""

    def test_query_availability(self, client):
        resp = client.get(
            "/v1/table-slots/availability",
            params={
                "storeId": "store-001",
                "date": "2026-06-15",
                "timeSlot": "10:00-12:00",
            },
        )
        assert resp.status_code == 200
        data = resp.json()
        assert isinstance(data, list)
        assert len(data) > 0


class TestWaitlist:
    """补位订阅测试"""

    def test_subscribe_waitlist(self, client):
        payload = {
            "storeId": "store-001",
            "date": "2026-06-15",
            "timeSlot": "10:00-12:00",
            "memberId": "member-001",
            "guestCount": 2,
        }
        resp = client.post("/v1/waitlist", json=payload)
        assert resp.status_code == 201
        assert "entryId" in resp.json()

    def test_unsubscribe_waitlist(self, client):
        payload = {
            "storeId": "store-001",
            "date": "2026-06-15",
            "timeSlot": "10:00-12:00",
            "memberId": "member-002",
            "guestCount": 2,
        }
        create_resp = client.post("/v1/waitlist", json=payload)
        entry_id = create_resp.json()["entryId"]

        del_resp = client.delete(f"/v1/waitlist/{entry_id}")
        assert del_resp.status_code == 204
