import os
from pathlib import Path
from dotenv import load_dotenv
from sqlalchemy import create_engine
from sqlalchemy.orm import declarative_base, sessionmaker
from sqlalchemy.pool import NullPool

BASE_DIR = Path(__file__).resolve().parent
ROOT_DIR = BASE_DIR.parent

# Ưu tiên .env trong Assignment/, sau đó tới .env ở root nếu có
load_dotenv(BASE_DIR / ".env")
load_dotenv(ROOT_DIR / ".env")


def _normalize_database_url(raw_url: str) -> str:
    url = raw_url.strip()
    if url.startswith("postgres://"):
        url = "postgresql+psycopg2://" + url[len("postgres://") :]
    elif url.startswith("postgresql://") and "+psycopg2" not in url:
        url = "postgresql+psycopg2://" + url[len("postgresql://") :]

    # Supabase / cloud Postgres yêu cầu SSL nếu không phải localhost
    is_local = "localhost" in url or "127.0.0.1" in url
    if not is_local and "sslmode=" not in url:
        separator = "&" if "?" in url else "?"
        url = f"{url}{separator}sslmode=require"
    return url


RAW_DATABASE_URL = os.getenv(
    "DATABASE_URL",
    "postgresql+psycopg2://postgres:postgres@localhost:5432/ita203_assignment",
)
DATABASE_URL = _normalize_database_url(RAW_DATABASE_URL)

# Dùng NullPool khi chạy serverless (Vercel) hoặc qua Supabase Supavisor Transaction Pooler (port 6543)
USE_NULL_POOL = bool(
    os.getenv("VERCEL") or ":6543" in DATABASE_URL or "pooler.supabase.com" in DATABASE_URL
)

engine_kwargs: dict = {"pool_pre_ping": True}
if USE_NULL_POOL:
    engine_kwargs["poolclass"] = NullPool

engine = create_engine(DATABASE_URL, **engine_kwargs)
SessionLocal = sessionmaker(autocommit=False, autoflush=False, bind=engine)
Base = declarative_base()
