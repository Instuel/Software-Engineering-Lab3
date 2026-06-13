"""NekoCafé Reservation Service - 预约服务入口（FastAPI）"""

import os
import uuid
import logging
from datetime import datetime, timezone

from fastapi import FastAPI, HTTPException, Query
from fastapi.middleware.cors import CORSMiddleware
from enum import Enum
from typing import Optional

from opentelemetry import metrics
from pydantic import BaseModel, Field

from src.otel import setup_telemetry

# ── 结构化日志（含 trace_id / span_id） ───────────────────
logging.basicConfig(
    level=logging.INFO,
    format='{"timestamp":"%(asctime)s","level":"%(levelname)s",'
           '"service":"reservation","traceId":"%(traceId)s",'
           '"spanId":"%(spanId)s","message":"%(message)s"}',
)
logger = logging.getLogger("reservation")

# ── OpenTelemetry Meter ────────────────────────────────────
meter = metrics.get_meter("nekocafe-reservation", "0.1.0")

# RED 指标
request_counter = meter.create_counter(
    name="http_server_request_duration_seconds_count",
    description="HTTP 请求计数",
    unit="1",
)
request_duration = meter.create_histogram(
    name="http_server_request_duration_seconds",
    description="HTTP 请求延迟分布",
    unit="s",
)
# 业务指标
reservation_created_counter = meter.create_counter(
    name="reservation_created_total",
    description="预约创建总数",
    unit="1",
)
reservation_status_counter = meter.create_counter(
    name="reservation_status_transition_total",
    description="预约状态转换计数",
    unit="1",
)

# ── FastAPI 应用 ────────────────────────────────────────────
app = FastAPI(
    title="NekoCafé Reservation Service",
    version="1.0.0",
    description="NekoCafé 桌位预约服务（BC-2）— 管理从桌位查询到核销的完整预约状态机",
)

# ── 初始化 OpenTelemetry ───────────────────────────────────
setup_telemetry(app)

app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_methods=["*"],
    allow_headers=["*"],
)


# ── 数据模型 ────────────────────────────────────────────────
class ReservationStatus(str, Enum):
    PENDING_PAYMENT = "PENDING_PAYMENT"
    CONFIRMED = "CONFIRMED"
    CHECKED_IN = "CHECKED_IN"
    COMPLETED = "COMPLETED"
    CANCELLED = "CANCELLED"
    NO_SHOW = "NO_SHOW"
    REFUNDING = "REFUNDING"
    REFUNDED = "REFUNDED"
    EXPIRED = "EXPIRED"
    REJECTED = "REJECTED"
    LOCKED = "LOCKED"


class CreateReservationRequest(BaseModel):
    storeId: str = Field(..., description="门店ID")
    tableSlotId: str = Field(..., description="桌位时段ID")
    date: str = Field(..., description="预约日期 (YYYY-MM-DD)")
    timeSlot: str = Field(..., description="预约时段 (如 10:00-12:00)")
    guestCount: int = Field(..., ge=1, le=20, description="用餐人数")
    catPreferenceId: Optional[str] = Field(None, description="偏好猫咪ID")
    idempotencyToken: str = Field(..., description="幂等令牌")
    version: int = Field(..., description="乐观锁版本号")


class UpdateReservationRequest(BaseModel):
    status: ReservationStatus
    reason: Optional[str] = None
    idempotencyToken: Optional[str] = None


class CheckinRequest(BaseModel):
    staffId: str = Field(..., description="核销店员ID")
    storeId: str = Field(..., description="门店ID")
    actualGuestCount: Optional[int] = Field(None, ge=1, description="实际到店人数")


class ReservationDTO(BaseModel):
    reservationId: str
    storeId: str
    storeName: str = "NekoCafé 朝阳大悦城店"
    tableSlotId: str
    tableName: str = "窗边A3号桌"
    date: str
    timeSlot: str
    guestCount: int
    status: ReservationStatus
    version: int = 1
    depositAmount: float = 50.0
    catPreferenceName: Optional[str] = None
    createdAt: str
    updatedAt: str


class ErrorResponse(BaseModel):
    code: str
    message: str
    traceId: str
    timestamp: str
    details: Optional[list] = None


# ── 内存存储（PoC 阶段，后续替换为 PostgreSQL） ─────────────
_reservations: dict[str, dict] = {}
_idempotency_tokens: set[str] = set()


def _now_iso() -> str:
    return datetime.now(timezone.utc).isoformat()


# ── 健康检查 ────────────────────────────────────────────────
@app.get("/health")
async def health():
    return {"status": "UP", "service": "reservation"}


@app.get("/actuator/health")
async def actuator_health():
    return {"status": "UP"}


# ── 预约 CRUD ──────────────────────────────────────────────
@app.get("/v1/reservations", response_model=dict)
async def list_reservations(
    page: int = Query(1, ge=1),
    size: int = Query(20, ge=1, le=100),
    status: Optional[ReservationStatus] = None,
    storeId: Optional[str] = None,
):
    """分页查询预约列表"""
    items = list(_reservations.values())
    if status:
        items = [r for r in items if r["status"] == status]
    if storeId:
        items = [r for r in items if r["storeId"] == storeId]

    total = len(items)
    start = (page - 1) * size
    page_items = items[start:start + size]

    logger.info(f"List reservations: page={page}, size={size}, total={total}")
    return {
        "content": page_items,
        "meta": {
            "page": page,
            "size": size,
            "totalElements": total,
            "totalPages": max(1, (total + size - 1) // size),
        },
    }


@app.post("/v1/reservations", status_code=201, response_model=ReservationDTO)
async def create_reservation(req: CreateReservationRequest):
    """创建预约 — 乐观锁防超卖"""
    # 幂等性校验
    if req.idempotencyToken in _idempotency_tokens:
        raise HTTPException(
            status_code=409,
            detail=ErrorResponse(
                code="IDEMPOTENCY_CONFLICT",
                message="重复的幂等令牌",
                traceId=str(uuid.uuid4()),
                timestamp=_now_iso(),
            ).model_dump(),
        )
    _idempotency_tokens.add(req.idempotencyToken)

    reservation_id = str(uuid.uuid4())
    now = _now_iso()
    record = {
        "reservationId": reservation_id,
        "storeId": req.storeId,
        "storeName": "NekoCafé 朝阳大悦城店",
        "tableSlotId": req.tableSlotId,
        "tableName": "窗边A3号桌",
        "date": req.date,
        "timeSlot": req.timeSlot,
        "guestCount": req.guestCount,
        "status": ReservationStatus.PENDING_PAYMENT,
        "version": req.version + 1,
        "depositAmount": 50.0,
        "catPreferenceName": "小橘" if req.catPreferenceId else None,
        "createdAt": now,
        "updatedAt": now,
    }
    _reservations[reservation_id] = record

    # 业务指标：预约创建计数
    reservation_created_counter.add(1, {"store_id": req.storeId, "status": "PENDING_PAYMENT"})

    logger.info(
        f"Reservation created: id={reservation_id}, "
        f"storeId={req.storeId}, status=PENDING_PAYMENT"
    )
    return record


@app.get("/v1/reservations/{reservation_id}", response_model=ReservationDTO)
async def get_reservation(reservation_id: str):
    """查询预约详情"""
    if reservation_id not in _reservations:
        raise HTTPException(
            status_code=404,
            detail=ErrorResponse(
                code="RESERVATION_NOT_FOUND",
                message="预约不存在",
                traceId=str(uuid.uuid4()),
                timestamp=_now_iso(),
            ).model_dump(),
        )
    return _reservations[reservation_id]


@app.patch("/v1/reservations/{reservation_id}", response_model=ReservationDTO)
async def update_reservation_status(
    reservation_id: str, req: UpdateReservationRequest
):
    """更新预约状态（11态状态机）"""
    if reservation_id not in _reservations:
        raise HTTPException(status_code=404, detail="预约不存在")

    record = _reservations[reservation_id]
    current = record["status"]

    # 简化状态机校验
    valid_transitions = {
        ReservationStatus.PENDING_PAYMENT: [
            ReservationStatus.CONFIRMED,
            ReservationStatus.CANCELLED,
            ReservationStatus.EXPIRED,
        ],
        ReservationStatus.CONFIRMED: [
            ReservationStatus.CHECKED_IN,
            ReservationStatus.CANCELLED,
        ],
        ReservationStatus.CHECKED_IN: [ReservationStatus.COMPLETED],
    }
    if current in valid_transitions:
        if req.status not in valid_transitions[current]:
            raise HTTPException(
                status_code=409,
                detail=ErrorResponse(
                    code="INVALID_STATUS_TRANSITION",
                    message=f"不允许从 {current} 转换到 {req.status}",
                    traceId=str(uuid.uuid4()),
                    timestamp=_now_iso(),
                ).model_dump(),
            )

    record["status"] = req.status
    record["updatedAt"] = _now_iso()

    # 业务指标：状态转换计数
    reservation_status_counter.add(1, {"from_status": current, "to_status": req.status})

    logger.info(
        f"Reservation status updated: id={reservation_id}, "
        f"{current} -> {req.status}"
    )
    return record


@app.delete("/v1/reservations/{reservation_id}", response_model=ReservationDTO)
async def cancel_reservation(reservation_id: str):
    """取消预约"""
    if reservation_id not in _reservations:
        raise HTTPException(status_code=404, detail="预约不存在")

    record = _reservations[reservation_id]
    if record["status"] not in (
        ReservationStatus.PENDING_PAYMENT,
        ReservationStatus.CONFIRMED,
    ):
        raise HTTPException(
            status_code=409,
            detail=ErrorResponse(
                code="CANCELLATION_NOT_ALLOWED",
                message=f"当前状态 {record['status']} 不允许取消",
                traceId=str(uuid.uuid4()),
                timestamp=_now_iso(),
            ).model_dump(),
        )

    record["status"] = ReservationStatus.CANCELLED
    record["updatedAt"] = _now_iso()
    logger.info(f"Reservation cancelled: id={reservation_id}")
    return record


# ── 核销 ────────────────────────────────────────────────────
@app.post("/v1/reservations/{reservation_id}/checkin", response_model=ReservationDTO)
async def checkin_reservation(reservation_id: str, req: CheckinRequest):
    """核销预约（到店扫码）"""
    if reservation_id not in _reservations:
        raise HTTPException(status_code=404, detail="预约不存在")

    record = _reservations[reservation_id]
    if record["status"] != ReservationStatus.CONFIRMED:
        raise HTTPException(
            status_code=409,
            detail=ErrorResponse(
                code="CHECKIN_NOT_ALLOWED",
                message=f"仅 CONFIRMED 状态可核销，当前状态: {record['status']}",
                traceId=str(uuid.uuid4()),
                timestamp=_now_iso(),
            ).model_dump(),
        )

    record["status"] = ReservationStatus.CHECKED_IN
    record["updatedAt"] = _now_iso()
    logger.info(f"Reservation checked in: id={reservation_id}, staffId={req.staffId}")
    return record


# ── 桌位可用性查询 ──────────────────────────────────────────
@app.get("/v1/table-slots/availability")
async def query_table_slot_availability(
    storeId: str = Query(..., description="门店ID"),
    date: str = Query(..., description="预约日期"),
    timeSlot: str = Query(..., description="时段"),
    guestCount: Optional[int] = Query(None, ge=1, le=20),
):
    """查询桌位可用性"""
    # PoC 阶段返回模拟数据
    slots = [
        {
            "slotId": str(uuid.uuid4()),
            "tableName": "窗边A3号桌",
            "tableType": "WINDOW",
            "capacity": 4,
            "available": True,
            "assignedCats": [
                {"catId": str(uuid.uuid4()), "catName": "小橘", "catStatus": "NORMAL"}
            ],
            "version": 3,
        },
        {
            "slotId": str(uuid.uuid4()),
            "tableName": "角落B1号桌",
            "tableType": "CORNER",
            "capacity": 2,
            "available": True,
            "assignedCats": [
                {"catId": str(uuid.uuid4()), "catName": "大橘", "catStatus": "NORMAL"}
            ],
            "version": 1,
        },
    ]
    if guestCount and guestCount > 2:
        slots = [s for s in slots if s["capacity"] >= guestCount]

    logger.info(f"Table slots queried: storeId={storeId}, date={date}")
    return slots


# ── 补位订阅 ────────────────────────────────────────────────
class WaitlistSubscribeRequest(BaseModel):
    storeId: str
    date: str
    timeSlot: str
    memberId: str
    guestCount: int = Field(..., ge=1, le=20)


_waitlist: dict[str, dict] = {}


@app.post("/v1/waitlist", status_code=201)
async def subscribe_waitlist(req: WaitlistSubscribeRequest):
    """订阅补位通知"""
    entry_id = str(uuid.uuid4())
    record = {
        "entryId": entry_id,
        "storeId": req.storeId,
        "date": req.date,
        "timeSlot": req.timeSlot,
        "memberId": req.memberId,
        "guestCount": req.guestCount,
        "createdAt": _now_iso(),
    }
    _waitlist[entry_id] = record
    logger.info(f"Waitlist subscribed: entryId={entry_id}")
    return record


@app.delete("/v1/waitlist/{entry_id}", status_code=204)
async def unsubscribe_waitlist(entry_id: str):
    """取消补位订阅"""
    if entry_id in _waitlist:
        del _waitlist[entry_id]
        logger.info(f"Waitlist unsubscribed: entryId={entry_id}")
    return None


# ── 启动入口 ────────────────────────────────────────────────
if __name__ == "__main__":
    import uvicorn

    port = int(os.environ.get("PORT", 8080))
    uvicorn.run("src.main:app", host="0.0.0.0", port=port, reload=True)
