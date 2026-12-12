from datetime import datetime
from typing import Literal, Optional
from pydantic import BaseModel, ConfigDict, Field

PriorityType = Literal["High", "Medium", "Low"]
StatusType = Literal["Pending", "Processing", "Completed", "Cancelled"]


class OrderBase(BaseModel):
    customer_name: str = Field(..., min_length=1, max_length=150)
    customer_email: Optional[str] = Field(default=None, max_length=200)
    product_description: str = Field(..., min_length=3)
    status: StatusType = Field(default="Pending")


class OrderCreate(OrderBase):
    """Nếu priority là None hoặc 'Auto', hệ thống sẽ dùng ML model để tự phân loại."""

    priority: Optional[Literal["Auto", "High", "Medium", "Low"]] = Field(default="Auto")


class OrderUpdate(OrderBase):
    priority: PriorityType


class OrderResponse(BaseModel):
    order_id: int
    customer_name: str
    customer_email: Optional[str] = None
    product_description: str
    priority: str
    status: str
    created_at: datetime

    model_config = ConfigDict(from_attributes=True)


class PredictPriorityRequest(BaseModel):
    product_description: str = Field(..., min_length=3)


class PredictPriorityResponse(BaseModel):
    priority: str
    probabilities: dict[str, float]


class OrderLogResponse(BaseModel):
    id: int
    order_id: int
    action: str
    email_subject: Optional[str] = None
    email_body: Optional[str] = None
    status: str
    error_message: Optional[str] = None
    created_at: datetime

    model_config = ConfigDict(from_attributes=True)


class OrderCreateResult(BaseModel):
    order: OrderResponse
    ai_predicted: bool
    email_job_log_id: Optional[int] = None
