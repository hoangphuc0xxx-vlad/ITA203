from contextlib import asynccontextmanager
import os
from pathlib import Path
from secrets import compare_digest
from urllib.parse import quote_plus

from fastapi import BackgroundTasks, Depends, FastAPI, Form, HTTPException, Request, Security, status
from fastapi.responses import HTMLResponse, RedirectResponse
from fastapi.security import APIKeyHeader
from fastapi.templating import Jinja2Templates
from sqlalchemy import text
from sqlalchemy.orm import Session

from database import Base, SessionLocal, engine
from logger_config import logger
from models import Order, OrderLog
from schemas import (
    OrderCreate,
    OrderCreateResult,
    OrderLogResponse,
    OrderResponse,
    OrderUpdate,
    PredictPriorityRequest,
    PredictPriorityResponse,
)
from services import (
    background_draft_email_job,
    load_priority_model,
    predict_order_priority,
)

BASE_DIR = Path(__file__).resolve().parent
templates = Jinja2Templates(directory=str(BASE_DIR / "templates"))
api_key_header = APIKeyHeader(name="X-API-Key", auto_error=False)


def _ensure_tables() -> None:
    try:
        Base.metadata.create_all(bind=engine)
    except Exception as exc:
        logger.error("Không thể khởi tạo bảng DB khi startup: %s", exc)


@asynccontextmanager
async def lifespan(app: FastAPI):
    logger.info("Ứng dụng ITA203 Assignment đang khởi động...")
    _ensure_tables()
    load_priority_model()
    yield
    logger.info("Ứng dụng ITA203 Assignment đang tắt")


app = FastAPI(
    title="ITA203 Assignment — Quản lý & Phân loại Đơn hàng AI",
    lifespan=lifespan,
)


def get_db():
    db = SessionLocal()
    try:
        yield db
    finally:
        db.close()


def get_api_key(api_key: str | None = Security(api_key_header)) -> str:
    """Xác thực X-API-Key cho các endpoint /api/* (Y4)."""
    expected_key = os.getenv("API_SECRET_KEY", "").strip()
    if not expected_key or not api_key or not compare_digest(api_key, expected_key):
        logger.error("Từ chối truy cập API: X-API-Key thiếu hoặc không hợp lệ")
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Could not validate API Key",
        )
    return api_key


def _get_order_or_404(order_id: int, db: Session) -> Order:
    order = db.query(Order).filter(Order.order_id == order_id).first()
    if order is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"Order #{order_id} not found",
        )
    return order


def _enqueue_high_priority_email(
    order: Order,
    background_tasks: BackgroundTasks,
    db: Session,
) -> int:
    """Tạo bản ghi OrderLog ở trạng thái pending và đẩy tác vụ soạn email sang BackgroundTasks."""
    log_entry = OrderLog(
        order_id=order.order_id,
        action="AUTO_EMAIL_DRAFT",
        status="pending",
    )
    db.add(log_entry)
    db.commit()
    db.refresh(log_entry)
    background_tasks.add_task(background_draft_email_job, order.order_id, log_entry.id)
    logger.info("Đã xếp hàng BackgroundTask soạn email cho order_id=%s (log_id=%s)", order.order_id, log_entry.id)
    return log_entry.id


def _create_order_workflow(
    payload: OrderCreate,
    background_tasks: BackgroundTasks,
    db: Session,
) -> tuple[Order, bool, int | None]:
    """Luồng tạo đơn dùng chung cho cả giao diện web SSR và REST API."""
    ai_predicted = False
    resolved_priority = payload.priority or "Auto"

    if resolved_priority == "Auto":
        resolved_priority, _ = predict_order_priority(payload.product_description)
        ai_predicted = True
        logger.info("AI phân loại đơn hàng của '%s' -> %s", payload.customer_name, resolved_priority)

    order = Order(
        customer_name=payload.customer_name.strip(),
        customer_email=(payload.customer_email or "").strip() or None,
        product_description=payload.product_description.strip(),
        priority=resolved_priority,
        status=payload.status,
    )
    db.add(order)
    db.commit()
    db.refresh(order)

    log_id: int | None = None
    if order.priority == "High":
        log_id = _enqueue_high_priority_email(order, background_tasks, db)

    return order, ai_predicted, log_id


@app.get("/health")
def health_check(db: Session = Depends(get_db)):
    """Kiểm tra trạng thái kết nối Database (Supabase/Postgres) và ML Model."""
    model, model_err = load_priority_model()
    db_ok = False
    db_err = None
    try:
        db.execute(text("SELECT 1"))
        db_ok = True
    except Exception as exc:
        db_err = str(exc)
        logger.error("Health check DB error: %s", exc)

    return {
        "status": "ok" if (db_ok and model is not None) else "degraded",
        "database_connected": db_ok,
        "database_error": db_err,
        "ml_model_loaded": model is not None,
        "ml_model_error": model_err,
        "vercel_env": bool(os.getenv("VERCEL")),
    }


# ==================== SSR WEB UI (Module 1) ====================


@app.get("/", response_class=HTMLResponse)
def home(
    request: Request,
    notice: str | None = None,
    error: str | None = None,
    db: Session = Depends(get_db),
):
    model, _ = load_priority_model()
    orders = db.query(Order).order_by(Order.order_id.desc()).all()
    logs = db.query(OrderLog).order_by(OrderLog.id.desc()).limit(25).all()
    return templates.TemplateResponse(
        request=request,
        name="index.html",
        context={
            "orders": orders,
            "logs": logs,
            "model_ready": model is not None,
            "notice": notice,
            "error": error,
        },
    )


@app.post("/orders")
def web_create_order(
    background_tasks: BackgroundTasks,
    customer_name: str = Form(...),
    customer_email: str = Form(""),
    product_description: str = Form(...),
    priority: str = Form("Auto"),
    status_val: str = Form("Pending", alias="status"),
    db: Session = Depends(get_db),
):
    try:
        payload = OrderCreate(
            customer_name=customer_name,
            customer_email=customer_email or None,
            product_description=product_description,
            priority=priority,  # type: ignore[arg-type]
            status=status_val,  # type: ignore[arg-type]
        )
        order, ai_predicted, log_id = _create_order_workflow(payload, background_tasks, db)
        msg = f"Đã tạo đơn #{order.order_id} — Priority: {order.priority}"
        if ai_predicted:
            msg += " (AI phân loại)"
        if log_id is not None:
            msg += f" | Đã kích hoạt BackgroundTask soạn email (Log #{log_id})"
        return RedirectResponse(url=f"/?notice={quote_plus(msg)}", status_code=303)
    except Exception as exc:
        logger.error("Lỗi tạo đơn từ Web UI: %s", exc)
        return RedirectResponse(url=f"/?error={quote_plus(str(exc))}", status_code=303)


@app.post("/orders/{order_id}/update")
def web_update_order(
    order_id: int,
    background_tasks: BackgroundTasks,
    priority: str = Form(...),
    status_val: str = Form(..., alias="status"),
    db: Session = Depends(get_db),
):
    order = _get_order_or_404(order_id, db)
    old_priority = order.priority
    order.priority = priority
    order.status = status_val
    db.commit()

    msg = f"Đã cập nhật đơn #{order_id} ({priority} / {status_val})"
    if old_priority != "High" and priority == "High":
        log_id = _enqueue_high_priority_email(order, background_tasks, db)
        msg += f" | Đã kích hoạt soạn email tự động (Log #{log_id})"
    return RedirectResponse(url=f"/?notice={quote_plus(msg)}", status_code=303)


@app.post("/orders/{order_id}/draft-email")
def web_draft_email(
    order_id: int,
    background_tasks: BackgroundTasks,
    db: Session = Depends(get_db),
):
    order = _get_order_or_404(order_id, db)
    log_id = _enqueue_high_priority_email(order, background_tasks, db)
    msg = f"Đã đưa yêu cầu soạn email AI cho đơn #{order_id} vào BackgroundTasks (Log #{log_id})"
    return RedirectResponse(url=f"/?notice={quote_plus(msg)}", status_code=303)


@app.post("/orders/{order_id}/delete")
def web_delete_order(order_id: int, db: Session = Depends(get_db)):
    order = _get_order_or_404(order_id, db)
    db.delete(order)
    db.commit()
    logger.info("Đã xóa đơn hàng #%s qua Web UI", order_id)
    return RedirectResponse(url=f"/?notice={quote_plus(f'Đã xóa đơn hàng #{order_id}')}", status_code=303)


# ==================== PROTECTED JSON API (Modules 1-4 + Y4) ====================


@app.post("/api/predict", response_model=PredictPriorityResponse)
def api_predict_priority(
    payload: PredictPriorityRequest,
    _api_key: str = Depends(get_api_key),
):
    """Module 2: Dự đoán mức độ ưu tiên từ mô tả sản phẩm bằng TF-IDF + LogisticRegression."""
    try:
        label, probs = predict_order_priority(payload.product_description)
        logger.info("API /api/predict -> %s", label)
        return PredictPriorityResponse(priority=label, probabilities=probs)
    except RuntimeError as exc:
        raise HTTPException(status_code=status.HTTP_503_SERVICE_UNAVAILABLE, detail=str(exc))


@app.get("/api/orders", response_model=list[OrderResponse])
def api_list_orders(
    db: Session = Depends(get_db),
    _api_key: str = Depends(get_api_key),
):
    return db.query(Order).order_by(Order.order_id.desc()).all()


@app.post(
    "/api/orders",
    response_model=OrderCreateResult,
    status_code=status.HTTP_201_CREATED,
)
def api_create_order(
    payload: OrderCreate,
    background_tasks: BackgroundTasks,
    db: Session = Depends(get_db),
    _api_key: str = Depends(get_api_key),
):
    """Tạo đơn hàng (tự động phân loại AI nếu priority='Auto' và soạn email nền nếu High)."""
    try:
        order, ai_predicted, log_id = _create_order_workflow(payload, background_tasks, db)
        return OrderCreateResult(
            order=OrderResponse.model_validate(order),
            ai_predicted=ai_predicted,
            email_job_log_id=log_id,
        )
    except RuntimeError as exc:
        raise HTTPException(status_code=status.HTTP_503_SERVICE_UNAVAILABLE, detail=str(exc))


@app.get("/api/orders/{order_id}", response_model=OrderResponse)
def api_get_order(
    order_id: int,
    db: Session = Depends(get_db),
    _api_key: str = Depends(get_api_key),
):
    return _get_order_or_404(order_id, db)


@app.put("/api/orders/{order_id}", response_model=OrderResponse)
def api_update_order(
    order_id: int,
    payload: OrderUpdate,
    background_tasks: BackgroundTasks,
    db: Session = Depends(get_db),
    _api_key: str = Depends(get_api_key),
):
    order = _get_order_or_404(order_id, db)
    old_priority = order.priority
    for field, value in payload.model_dump().items():
        setattr(order, field, value)
    db.commit()
    db.refresh(order)

    if old_priority != "High" and order.priority == "High":
        _enqueue_high_priority_email(order, background_tasks, db)
    return order


@app.delete("/api/orders/{order_id}")
def api_delete_order(
    order_id: int,
    db: Session = Depends(get_db),
    _api_key: str = Depends(get_api_key),
):
    order = _get_order_or_404(order_id, db)
    db.delete(order)
    db.commit()
    logger.info("API đã xóa đơn hàng #%s", order_id)
    return {"message": f"Order #{order_id} deleted successfully"}


@app.post("/api/orders/{order_id}/draft-email", status_code=status.HTTP_202_ACCEPTED)
def api_trigger_draft_email(
    order_id: int,
    background_tasks: BackgroundTasks,
    db: Session = Depends(get_db),
    _api_key: str = Depends(get_api_key),
):
    order = _get_order_or_404(order_id, db)
    if order.priority != "High":
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Chỉ tự động soạn email cho đơn hàng có priority = High",
        )
    log_id = _enqueue_high_priority_email(order, background_tasks, db)
    return {"order_id": order_id, "log_id": log_id, "status": "pending"}


@app.get("/api/logs", response_model=list[OrderLogResponse])
def api_list_order_logs(
    order_id: int | None = None,
    db: Session = Depends(get_db),
    _api_key: str = Depends(get_api_key),
):
    query = db.query(OrderLog)
    if order_id is not None:
        query = query.filter(OrderLog.order_id == order_id)
    return query.order_by(OrderLog.id.desc()).all()
