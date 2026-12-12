from datetime import datetime, timezone
from sqlalchemy import Column, DateTime, ForeignKey, Integer, String, Text
from sqlalchemy.orm import relationship

from database import Base


class Order(Base):
    """ORM model quản lý đơn hàng (Module 1)."""

    __tablename__ = "orders"

    order_id = Column(Integer, primary_key=True, index=True)
    customer_name = Column(String(150), nullable=False)
    customer_email = Column(String(200), nullable=True)
    product_description = Column(Text, nullable=False)
    priority = Column(String(20), nullable=False, default="Medium")  # High / Medium / Low
    status = Column(String(30), nullable=False, default="Pending")  # Pending / Processing / Completed / Cancelled
    created_at = Column(
        DateTime(timezone=True),
        default=lambda: datetime.now(timezone.utc),
        nullable=False,
    )

    logs = relationship(
        "OrderLog",
        back_populates="order",
        cascade="all, delete-orphan",
        order_by="OrderLog.id.desc()",
    )


class OrderLog(Base):
    """ORM model lưu lịch sử email phản hồi tự động cho đơn hàng High priority (Module 3)."""

    __tablename__ = "order_logs"

    id = Column(Integer, primary_key=True, index=True)
    order_id = Column(
        Integer,
        ForeignKey("orders.order_id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    action = Column(String(60), nullable=False, default="AUTO_EMAIL_DRAFT")
    email_subject = Column(String(255), nullable=True)
    email_body = Column(Text, nullable=True)
    status = Column(String(20), nullable=False, default="pending")  # pending / done / failed
    error_message = Column(Text, nullable=True)
    created_at = Column(
        DateTime(timezone=True),
        default=lambda: datetime.now(timezone.utc),
        nullable=False,
    )

    order = relationship("Order", back_populates="logs")
