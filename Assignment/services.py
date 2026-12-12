import os
from pathlib import Path
import pickle
from typing import Any

from openai import OpenAI

from database import SessionLocal
from logger_config import logger
from models import Order, OrderLog

MODEL_PATH = Path(__file__).resolve().parent / "models" / "order_priority_model.pkl"
_cached_model: Any = None
_model_error: str | None = None


def load_priority_model() -> tuple[Any, str | None]:
    """Load pipeline TfidfVectorizer + LogisticRegression từ file .pkl."""
    global _cached_model, _model_error
    if _cached_model is not None:
        return _cached_model, None

    if not MODEL_PATH.exists():
        _model_error = f"Không tìm thấy file model tại {MODEL_PATH}. Hãy chạy train_model.py trước."
        logger.error(_model_error)
        return None, _model_error

    try:
        with MODEL_PATH.open("rb") as f:
            _cached_model = pickle.load(f)
        _model_error = None
        logger.info("Đã load mô hình ML phân loại đơn hàng từ %s", MODEL_PATH)
        return _cached_model, None
    except Exception as exc:
        _model_error = f"Lỗi khi load file model .pkl: {exc}"
        logger.error(_model_error)
        return None, _model_error


def predict_order_priority(product_description: str) -> tuple[str, dict[str, float]]:
    """Tiền xử lý và dự đoán mức độ ưu tiên (High / Medium / Low)."""
    model, err = load_priority_model()
    if model is None:
        raise RuntimeError(err or "ML model chưa sẵn sàng.")

    text = " ".join(product_description.strip().split())
    predicted_label = str(model.predict([text])[0])
    probs_raw = model.predict_proba([text])[0]
    classes = [str(c) for c in model.classes_]
    probabilities = {cls: round(float(prob), 4) for cls, prob in zip(classes, probs_raw)}
    return predicted_label, probabilities


def draft_high_priority_email(order: Order) -> tuple[str, str]:
    """Sử dụng OpenAI API soạn email phản hồi ưu tiên cho đơn hàng High priority."""
    subject = f"[Ưu tiên cao] Xác nhận xử lý khẩn cấp đơn hàng #{order.order_id}"

    if os.getenv("MOCK_LLM", "false").lower() == "true":
        body = (
            f"Kính gửi {order.customer_name},\n\n"
            f"Chúng tôi đã tiếp nhận đơn hàng #{order.order_id} với mức độ ưu tiên CAO (High).\n"
            f"Nội dung đơn hàng: {order.product_description}\n\n"
            "Đội ngũ vận hành đã kích hoạt quy trình xử lý hỏa tốc và sẽ phản hồi mã vận đơn "
            "cho quý khách trong thời gian sớm nhất.\n\n"
            "Trân trọng,\nBộ phận Chăm sóc Khách hàng"
        )
        return subject, body

    api_key = os.getenv("OPENAI_API_KEY", "").strip()
    if not api_key or api_key.startswith("your-"):
        raise RuntimeError(
            "Chưa cấu hình OPENAI_API_KEY hợp lệ (hoặc bật MOCK_LLM=true để kiểm thử)."
        )

    model_name = os.getenv("OPENAI_MODEL", "gpt-4o-mini").strip()
    base_url = os.getenv("OPENAI_BASE_URL", "").strip() or None
    client = OpenAI(api_key=api_key, base_url=base_url)

    prompt = (
        "Hãy soạn một email phản hồi chuyên nghiệp, ngắn gọn bằng tiếng Việt để xác nhận "
        "với khách hàng rằng đơn hàng mức ưu tiên CAO (High) của họ đang được xử lý khẩn cấp.\n"
        f"- Mã đơn hàng: #{order.order_id}\n"
        f"- Tên khách hàng: {order.customer_name}\n"
        f"- Mô tả sản phẩm/yêu cầu: {order.product_description}\n"
        f"- Trạng thái hiện tại: {order.status}\n"
        "Trả về định dạng:\n"
        "Subject: <tiêu đề email>\n"
        "Body:\n<nội dung email>"
    )

    response = client.chat.completions.create(
        model=model_name,
        messages=[
            {
                "role": "system",
                "content": "Bạn là chuyên viên chăm sóc khách hàng chuyên nghiệp của hệ thống quản lý đơn hàng.",
            },
            {"role": "user", "content": prompt},
        ],
    )
    raw_text = (response.choices[0].message.content or "").strip()
    if raw_text.startswith("Subject:") and "Body:" in raw_text:
        head, body_part = raw_text.split("Body:", 1)
        parsed_subject = head.replace("Subject:", "", 1).strip()
        return parsed_subject or subject, body_part.strip()
    return subject, raw_text


def background_draft_email_job(order_id: int, log_id: int) -> None:
    """
    BackgroundTasks job: mở DB session riêng, gọi OpenAI API soạn email cho đơn hàng High
    và cập nhật kết quả vào bảng OrderLogs.
    """
    db = SessionLocal()
    try:
        order = db.query(Order).filter(Order.order_id == order_id).first()
        log_entry = db.query(OrderLog).filter(OrderLog.id == log_id).first()
        if order is None or log_entry is None:
            logger.warning("Không tìm thấy order_id=%s hoặc log_id=%s khi chạy background task", order_id, log_id)
            return

        logger.info("Bắt đầu BackgroundTask soạn email cho order_id=%s (log_id=%s)", order_id, log_id)
        try:
            subject, body = draft_high_priority_email(order)
            log_entry.email_subject = subject
            log_entry.email_body = body
            log_entry.status = "done"
            log_entry.error_message = None
            db.commit()
            logger.info("Hoàn thành soạn email tự động cho order_id=%s (log_id=%s)", order_id, log_id)
        except Exception as exc:
            log_entry.status = "failed"
            log_entry.error_message = str(exc)
            db.commit()
            logger.error("Lỗi khi soạn email tự động cho order_id=%s: %s", order_id, exc)
    finally:
        db.close()
