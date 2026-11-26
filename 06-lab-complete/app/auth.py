"""
API Key authentication (tiêu chí 6).

  • Client gửi header  X-API-Key: <key>
  • Key phải trùng biến môi trường AGENT_API_KEY
  • Thiếu hoặc sai key → HTTP 401 (cùng một thông báo, không tiết lộ là thiếu hay sai)
"""
import secrets
from fastapi import  HTTPException, Security
from fastapi.security import APIKeyHeader

from app.config import settings

api_key_header = APIKeyHeader(name="X-API-Key", auto_error=False)

def verify_api_key(api_key: str | None = Security(api_key_header)) -> str:
    """Kiểm tra header X-API-Key, dùng làm dependency cho /ask.

    Args:
        api_key: Giá trị header ``X-API-Key`` do FastAPI tự đọc; ``None`` nếu thiếu.

    Returns:
        API key hợp lệ, để endpoint dùng làm khóa cho rate limit.

    Raises:
        HTTPException: 401 khi thiếu key, sai key, hoặc server chưa cấu hình ``AGENT_API_KEY``.
    """
    expected = settings.agent_api_key
    if not api_key or \
        not expected or \
          not secrets.compare_digest(api_key.encode(), expected.encode()):
            raise HTTPException(
                status_code=401,
                detail="Invalid or missing API key. Include header: X-API-Key: <your-key>",
                headers={"WWW-Authenticate": "ApiKey"},
            )

    return api_key