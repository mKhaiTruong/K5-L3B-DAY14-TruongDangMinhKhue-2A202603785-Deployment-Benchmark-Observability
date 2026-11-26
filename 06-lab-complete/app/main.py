"""
Production AI Agent — Part 6 Final Project.

  • Log JSON một dòng / sự kiện (tiêu chí 10), GET /health (4), GET /ready (5)
  • POST /ask: API key (6) → rate limit (7) → budget (8) → LLM → ghi chi phí
  • Graceful shutdown qua lifespan (11): uvicorn tự chờ request đang chạy rồi mới tắt
"""
import json
import logging
import time
from contextlib import asynccontextmanager
from datetime import datetime, timezone

import redis
from fastapi import Depends, FastAPI, Request
from fastapi.responses import JSONResponse
from pydantic import BaseModel, Field

from app.config import settings
from app.auth import verify_api_key
from app.cost_guard import check_budget, record_cost
from app.rate_limiter import check_rate_limit
from app.redis_client import r, redis_healthy
from utils.mock_llm import ask as llm_ask


# ──────────────────────────────────────────────────────────
# Structured logging 
# ──────────────────────────────────────────────────────────

class JsonFormatter(logging.Formatter):
    def format(self, record: logging.LogRecord) -> str:
        """Chuyển bản ghi log thành chuỗi JSON.

        Args:
            record: Bản ghi log; field thêm qua ``extra={"fields": {...}}`` được gộp vào.

        Returns:
            Một dòng JSON, vd ``{"ts": "...", "lvl": "INFO", "event": "request", "status": 200}``.
        """
        payload = {
            "ts": datetime.fromtimestamp(record.created, timezone.utc).isoformat(),
            "lvl": record.levelname,
            "logger": record.name,
            "event": record.getMessage(),
        }

        payload.update(getattr(record, "fields", {}))
        if record.exc_info:
            payload["exc_type"] = record.exc_info[0].__name__  
        return json.dumps(payload, ensure_ascii=False)

_handler = logging.StreamHandler()
_handler.setFormatter(JsonFormatter())
logging.basicConfig(level=logging.INFO, handlers=[_handler], force=True)
logger = logging.getLogger("agent")

def log_event(event: str, level: int = logging.INFO, **fields) -> None:
    logger.log(level, event, extra={"fields": fields})


# ──────────────────────────────────────────────────────────
# Lifespan + graceful shutdown
# ──────────────────────────────────────────────────────────
START_TIME = time.time()

@asynccontextmanager
async def lifespan(app: FastAPI):
    log_event(
        "startup", 
        environment=settings.environment, 
        version=settings.app_version,
        redis_ok=redis_healthy())

    yield

    log_event(
        "shutdown", 
        uptime_seconds=round(time.time() - START_TIME, 1))

    r.close()

app = FastAPI(
    title="Production AI Agent", version=settings.app_version, 
    lifespan=lifespan)

@app.middleware("http")
async def log_requests(request: Request, call_next):
    started = time.perf_counter()
    status  = 500
    try:
        response = await call_next(request)
        status = response.status_code
        return response
    finally:
        log_event("request", method=request.method, path=request.url.path, status=status,
                  ms=round((time.perf_counter() - started) * 1000, 1))


# ──────────────────────────────────────────────────────────
# Xử lý lỗi: mã rõ ràng, không lộ stack trace cho client
# ──────────────────────────────────────────────────────────
@app.exception_handler(redis.RedisError)
async def redis_error_handler(request: Request, exc: redis.RedisError) -> JSONResponse:
    """Trả 503 khi Redis lỗi giữa chừng (vd Redis chết lúc đang xử lý /ask)."""
    log_event("redis_error", logging.ERROR, path=request.url.path, error=type(exc).__name__)
    return JSONResponse(status_code=503, content={"error": "Service temporarily unavailable"})

@app.exception_handler(Exception)
async def unhandled_error_handler(request: Request, exc: Exception) -> JSONResponse:
    """Trả 500 với thông báo chung cho mọi lỗi chưa lường trước."""
    log_event("unhandled_error", logging.ERROR, path=request.url.path, error=type(exc).__name__)
    return JSONResponse(status_code=500, content={"error": "Internal server error"})


# ──────────────────────────────────────────────────────────
# Health / readiness
# ──────────────────────────────────────────────────────────

@app.get("/health")
def health() -> dict:
    return {
        "status": "ok",
        "uptime_seconds": round(time.time() - START_TIME, 1),
        "version": settings.app_version,
        "environment": settings.environment,
    }

@app.get("/ready")
def ready():
    """Readiness: 200 khi Redis kết nối được, 503 khi không (load balancer tạm ngừng gửi traffic)."""
    if not redis_healthy():
        return JSONResponse(status_code=503, content={"ready": False, "redis": "unavailable"})
    return {"ready": True, "redis": "ok"}


# ──────────────────────────────────────────────────────────
# Agent endpoint
# ──────────────────────────────────────────────────────────

class AskRequest(BaseModel):
    question: str = Field(..., min_length=1, max_length=2000)
    user_id: str | None = Field(default=None, max_length=128)


@app.post("/ask")
def ask(body: AskRequest, api_key: str = Depends(verify_api_key)) -> dict:
    """Trả lời câu hỏi sau khi qua đủ 3 lớp bảo vệ.

    Thứ tự: API key (401) → rate limit (429) → budget (402) → gọi LLM → ghi chi phí.

    Args:
        body: Câu hỏi (1–2000 ký tự) và ``user_id`` tùy chọn.
        api_key: Key đã được ``verify_api_key`` kiểm tra, dùng làm khóa rate limit.

    Returns:
        Câu hỏi, câu trả lời và chi phí request, vd
        ``{"question": "...", "answer": "...", "usage": {"cost_usd": 0.0000186}}``.
    """
    check_rate_limit(api_key)
    check_budget()

    answer = llm_ask(body.question)

    input_tokens = len(body.question.split()) * 2   # ước lượng token (mock)
    output_tokens = len(answer.split()) * 2
    cost = record_cost(input_tokens, output_tokens)

    log_event("ask", question_length=len(body.question), cost_usd=round(cost, 8))
    return {
        "question": body.question,
        "answer": answer,
        "usage": {"input_tokens": input_tokens, "output_tokens": output_tokens,
                  "cost_usd": round(cost, 8)},
    }