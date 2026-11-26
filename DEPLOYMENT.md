# Deployment Information

## Public URL

https://agent-production-218f5aad.up.railway.app

## Platform

Railway (gói Hobby). Project `day14-agent`, 2 service:

| Service | Nguồn | Ghi chú |
|---|---|---|
| `agent` | `railway up` từ thư mục `06-lab-complete/`, build bằng `Dockerfile` (theo `railway.toml`: `builder = "DOCKERFILE"`, `healthcheckPath = "/health"`) | Lắng nghe theo `PORT` do Railway cấp (`CMD` dùng `${PORT:-8000}`), 2 worker uvicorn |
| `Redis` | Database Redis của Railway | Agent kết nối qua mạng nội bộ `redis.railway.internal:6379` |

## Test Commands

Đặt `BASE` là URL public và `AGENT_API_KEY` là key đã đặt trên Railway (lấy bằng `railway variables --service agent --kv`, không ghi vào repo). Mỗi lệnh chỉ in mã HTTP.

```bash
BASE=https://agent-production-218f5aad.up.railway.app

curl -sS -o /dev/null -w '%{http_code}\n' "$BASE/health"     # 200
curl -sS -o /dev/null -w '%{http_code}\n' "$BASE/ready"      # 200
curl -sS -o /dev/null -w '%{http_code}\n' -X POST "$BASE/ask" -H 'Content-Type: application/json' -d '{"question":"Hello"}'   # 401
curl -sS -o /dev/null -w '%{http_code}\n' -X POST "$BASE/ask" -H 'Content-Type: application/json' -H "X-API-Key: $AGENT_API_KEY" -d '{"question":"Hello"}'   # 200
```

Kết quả (2026-11-26): `200`, `200`, `401`, `200`.

```text
$ curl -s $BASE/health
{"status":"ok","uptime_seconds":36.5,"version":"1.0.0","environment":"production"}

$ curl -s $BASE/ready
{"ready":true,"redis":"ok"}
```

`python check_production_ready.py --public-url https://agent-production-218f5aad.up.railway.app`:

```text
✅ Public URL: GET https://agent-production-218f5aad.up.railway.app/health → 200
```

### API test (với authentication)

```bash
curl -X POST "$BASE/ask" \
  -H "X-API-Key: $AGENT_API_KEY" \
  -H "Content-Type: application/json" \
  -d '{"user_id": "test", "question": "Hello"}'
```

## Environment Variables Set

Đặt trên Railway (service `agent` → Variables), không ghi trong code hay trong repo:

| Biến | Giá trị |
|---|---|
| `AGENT_API_KEY` | sinh ngẫu nhiên (`secrets.token_urlsafe(24)`), giá trị ẩn |
| `REDIS_URL` | `${{Redis.REDIS_URL}}` (biến tham chiếu, Railway tự điền địa chỉ nội bộ của service Redis) |
| `ENVIRONMENT` | `production` (thiếu `AGENT_API_KEY` thì app không khởi động) |
| `RATE_LIMIT_PER_MINUTE` | `10` |
| `DAILY_BUDGET_USD` | `1.0` |
| `APP_VERSION` | `1.0.0` |
| `PORT` | do Railway tự cấp |

## Screenshots

- [Deployment dashboard](screenshots/dashboard.png)
- [Service running](screenshots/running.png)
- [Test results](screenshots/test.png)
