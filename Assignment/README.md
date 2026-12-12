# ITA203 Assignment — Hệ thống hỗ trợ phân loại và đánh giá đơn hàng tự động

## 1. Kiến trúc & Các Module đã triển khai
- **Module 1 (Quản lý đơn hàng — CRUD + SSR)**:
  - ORM `Order` (`order_id`, `customer_name`, `customer_email`, `product_description`, `priority`, `status`, `created_at`).
  - Giao diện SSR ([templates/index.html](templates/index.html)) tại `GET /` và REST API `/api/orders`.
- **Module 2 (AI phân loại đơn hàng — Scikit-Learn + `.pkl`)**:
  - Tập dữ liệu mẫu tại `data/orders_dataset.csv`.
  - [train_model.py](train_model.py) tiền xử lý văn bản `product_description` bằng `TfidfVectorizer`, huấn luyện `LogisticRegression` và lưu pipeline vào `models/order_priority_model.pkl`.
  - Tự động phân loại `High / Medium / Low` khi tạo đơn (`priority="Auto"`) hoặc qua `POST /api/predict`.
- **Module 3 (Tự động soạn email phản hồi — OpenAI + BackgroundTasks + OrderLogs)**:
  - Khi đơn hàng có `priority == "High"`, hệ thống tạo bản ghi `OrderLog` (`status="pending"`), đẩy `background_draft_email_job` vào `BackgroundTasks`, gọi OpenAI API soạn email và lưu kết quả (`email_subject`, `email_body`, `status="done"`) vào bảng `order_logs`.
- **Module 4 & Tiêu chí Y3, Y4 (Vercel + Supabase Supavisor + Bảo mật + Logging)**:
  - [database.py](database.py) tự chuẩn hóa URL `postgres://` và dùng `NullPool` + `sslmode=require` khi kết nối qua Supabase Supavisor (cổng `6543`) hoặc khi chạy trên Vercel (`VERCEL=1`).
  - [main.py](main.py) bảo vệ toàn bộ `/api/*` bằng header `X-API-Key` (`APIKeyHeader`), trả `403 Forbidden` khi sai/thiếu key.
  - [logger_config.py](logger_config.py) ghi log `stdout` (xem được trên Vercel Logs) và `app.log` khi chạy local.

## 2. Chạy thử trên máy local (Windows, PowerShell)
```powershell
cd Assignment
..\.venv312\Scripts\Activate.ps1
python train_model.py
Copy-Item .env.example .env
# Sửa DATABASE_URL và API_SECRET_KEY trong .env trước khi chạy
fastapi dev main.py
```
Mở:
- Giao diện Web: http://127.0.0.1:8000/
- Swagger UI: http://127.0.0.1:8000/docs (bấm **Authorize** và nhập giá trị `API_SECRET_KEY` trong `.env`).

## 3. Hướng dẫn triển khai lên Vercel + Supabase (Module 4)
1. **Supabase**:
   - Tạo project trên Supabase → vào **Connect / Database Settings** → chọn **Transaction pooler (Supavisor, port 6543)**.
   - Copy chuỗi URI có dạng:
     `postgresql://postgres.<PROJECT_REF>:<PASSWORD>@aws-0-<REGION>.pooler.supabase.com:6543/postgres`
2. **Vercel**:
   - Import repo GitHub vào Vercel Dashboard.
   - Trong phần **Build and Deployment / Root Directory**, chọn thư mục **`Assignment`** (rất quan trọng để Vercel đọc đúng `Assignment/vercel.json`, `Assignment/requirements.txt` và giữ dung lượng bundle gọn dưới 250 MB).
   - Vào **Settings → Environment Variables**, thêm:
     - `DATABASE_URL`: URI Supavisor cổng `6543` ở bước 1.
     - `OPENAI_API_KEY`: API key OpenAI thật của bạn (`sk-...`).
     - `API_SECRET_KEY`: Key bảo mật bạn tự đặt cho `/api/*`.
     - `MOCK_LLM`: `false` (để gọi OpenAI thật).
   - Nhấn **Deploy** và kiểm tra `/health` trên domain `.vercel.app` để xác nhận `database_connected: true` và `ml_model_loaded: true`.
