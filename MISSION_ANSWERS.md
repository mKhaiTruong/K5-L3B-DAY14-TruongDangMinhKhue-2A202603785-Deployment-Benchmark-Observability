# Day 14 Lab - Mission Answers

> Môi trường chạy: WSL2 Ubuntu, Python 3.12.3 (`.venv` ở gốc repo, `os.name == "posix"`).

## Part 1: Localhost vs Production

### Exercise 1.1: Anti-patterns found

File: `01-localhost-vs-production/develop/app.py`

| # | Dòng | Anti-pattern | Hậu quả |
|---|---|---|---|
| 1 | 17–18 | Hardcode secret: `OPENAI_API_KEY = "sk-..."`, `DATABASE_URL` chứa `admin:password123` | Push lên GitHub là lộ key và mật khẩu DB; secret còn nằm mãi trong lịch sử git |
| 2 | 34 | `print(f"[DEBUG] Using key: {OPENAI_API_KEY}")`: in secret ra log | Ai đọc được log (log aggregator, đồng nghiệp, dịch vụ ngoài) đều thấy key |
| 3 | 33, 38 | Dùng `print()` thay cho logging có cấu trúc | Không có level, không có timestamp, không parse hay lọc được trong Loki/Datadog |
| 4 | 21–22 | `DEBUG = True`, `MAX_TOKENS = 500` ghi cứng trong code | Muốn đổi theo môi trường (dev/staging/prod) thì phải sửa code và deploy lại |
| 5 | 42 | Không có endpoint `/health` | Agent treo hoặc crash thì nền tảng không biết để restart |
| 6 | 51 | `host="localhost"` | Chạy trong container thì bên ngoài không gọi vào được, phải bind `0.0.0.0` |
| 7 | 52 | `port=8000` cố định | Railway/Render cấp port qua biến `PORT`, app sẽ không nhận được traffic |
| 8 | 53 | `reload=True` cố định | Chế độ dev (theo dõi file, tự restart) chạy luôn ở production: tốn tài nguyên |
| 9 | — | Không xử lý SIGTERM | Khi deploy hoặc scale, request đang xử lý bị cắt ngang |

Ghi chú: dòng 7 `import os` nhưng không dùng, tức là app không đọc biến môi trường nào.

### Exercise 1.2: Chạy basic version

Chạy: `cd 01-localhost-vs-production/develop && python app.py`

```text
$ curl -i -X POST "http://localhost:8000/ask?question=Hello"
HTTP/1.1 200 OK
{"answer":"Agent đang hoạt động tốt! (mock response) Hỏi thêm câu hỏi đi nhé."}

$ curl -i -X POST http://localhost:8000/ask -H "Content-Type: application/json" -d '{"question": "Hello"}'
HTTP/1.1 422 Unprocessable Entity
{"detail":[{"type":"missing","loc":["query","question"],"msg":"Field required","input":null}]}

$ curl -i http://localhost:8000/health
HTTP/1.1 404 Not Found
{"detail":"Not Found"}
```

Log server (trích):

```text
INFO:     Will watch for changes in these directories: [...]     <- reload=True
INFO:     Uvicorn running on http://localhost:8000                <- host localhost, port cứng
[DEBUG] Got question: Hello                                       <- print thay logging
[DEBUG] Using key: sk-hardcoded-fake-key-never-do-this            <- secret lộ ra log
```

**Quan sát:** app chạy được và trả lời 200, nhưng chưa production-ready: không có health check (404), secret bị in ra log, chỉ nghe ở `localhost:8000`. Bản develop nhận `question` qua query string nên gửi JSON body bị 422.

### Exercise 1.3: Comparison table

File: `01-localhost-vs-production/production/app.py` và `config.py`

| Feature | Develop | Production | Tại sao quan trọng? |
|---|---|---|---|
| Config | Hardcode `DEBUG`, `MAX_TOKENS` (dòng 21–22) | Đọc từ env qua dataclass `Settings` trong `config.py` (dòng 17–35) | Cùng một code chạy được ở dev/staging/prod, chỉ cần đổi env, không phải sửa code |
| Secrets | Key và password nằm trong code (dòng 17–18) | `os.getenv("OPENAI_API_KEY")`; `validate()` báo lỗi nếu thiếu `AGENT_API_KEY` khi `ENVIRONMENT=production` (`config.py` dòng 42–43) | Code public không lộ secret; thiếu config quan trọng thì app dừng ngay lúc khởi động (fail fast) |
| Host | `localhost` (dòng 51) | `0.0.0.0` từ `HOST` (`app.py` dòng 196) | Container chỉ nhận được kết nối từ bên ngoài khi bind `0.0.0.0` |
| Port | Cố định 8000 (dòng 52) | Từ biến `PORT` (`app.py` dòng 197) | Nền tảng cloud cấp port động qua biến `PORT` |
| Health check | Không có (gọi thử ra 404) | `/health` liveness (dòng 135) + `/ready` readiness (dòng 152) | Nền tảng dựa vào `/health` để restart app; load balancer dựa vào `/ready` để quyết định có gửi traffic vào không |
| Logging | `print()`, in ra cả secret (dòng 33–38) | Logging theo format JSON, chỉ ghi metadata (độ dài câu hỏi, IP), không ghi secret (dòng 28–31, 111–122) | Log aggregator đọc và lọc được; không lộ dữ liệu nhạy cảm |
| Shutdown | Tắt đột ngột | `lifespan` tắt `is_ready` khi shutdown + đăng ký handler SIGTERM (dòng 39–67, 180–189) | Khi deploy hoặc scale không cắt ngang request đang chạy |
| Reload / debug | `reload=True` cố định (dòng 53) | Chỉ reload khi `DEBUG=true` (dòng 198) | Production không cần reload, tiết kiệm tài nguyên |
| Input | `question` qua query string | Đọc JSON body, thiếu `question` trả 422 kèm thông báo rõ ràng (dòng 104–108) | API rõ ràng, lỗi đầu vào có thông báo dễ hiểu, không lộ stack trace |

Kết quả chạy production (`cd 01-localhost-vs-production/production && python app.py`):

```text
$ curl -i http://localhost:8000/health
HTTP/1.1 200 OK
{"status":"ok","uptime_seconds":3.5,"version":"1.0.0","environment":"development","timestamp":"2026-11-26T07:24:44.527795+00:00"}

$ curl -i http://localhost:8000/ready
HTTP/1.1 200 OK
{"ready":true}

$ curl -i -X POST http://localhost:8000/ask -H "Content-Type: application/json" -d '{"question": "Hello"}'
HTTP/1.1 200 OK
{"question":"Hello","answer":"Tôi là AI agent được deploy lên cloud. Câu hỏi của bạn đã được nhận.","model":"gpt-4o-mini"}

$ curl -i -X POST http://localhost:8000/ask -H "Content-Type: application/json" -d '{}'
HTTP/1.1 422 Unprocessable Entity
{"detail":"question field is required"}
```

Gửi SIGTERM (`pkill -TERM -f "python app.py"`): uvicorn ghi log `Shutting down` → `Waiting for application shutdown` → `Application shutdown complete`, process thoát với exit code 0.

### Nhận xét thêm: bản production vẫn còn lỗi

1. **Log JSON của app không hiện ra.** `app.py` dòng 24 import `config` trước khi gọi `logging.basicConfig` ở dòng 28. Lúc import, `config.py` dòng 45 gọi `logging.warning(...)`: root logger chưa có handler nên Python tự cấu hình với format mặc định và level `WARNING` (log in ra `WARNING:root:OPENAI_API_KEY not set — using mock LLM`). `basicConfig` ở dòng 28 vì vậy không có tác dụng, và mọi `logger.info(...)` (startup, agent_request, agent_response) bị bỏ qua. Cách sửa: cấu hình logging trước mọi import có thể log, hoặc dùng `basicConfig(..., force=True)`.
2. **Format log chưa phải JSON hợp lệ.** Dòng 30 đặt `json.dumps(...)` vào trong `"msg":"%(message)s"`, nên kết quả có dấu `"` lồng nhau (`"msg":"{"event":...}"`) và không parse được.
3. **File `.env` không được đọc.** `requirements.txt` có `python-dotenv` nhưng `config.py` không gọi `load_dotenv()`, nên `cp .env.example .env` không có tác dụng; app chỉ đọc biến môi trường đã export.

### Checkpoint 1

- **Vì sao hardcode secret nguy hiểm:** code được push, fork, chia sẻ; secret nằm trong lịch sử git kể cả khi đã xoá file. Bot quét GitHub public tìm key chỉ trong vài phút. Cách đúng: đọc từ biến môi trường, chỉ commit `.env.example`.
- **Dùng environment variables:** `os.getenv("PORT", "8000")`, gom vào một chỗ (`config.py`) và validate lúc khởi động.
- **Vai trò của health check:** `/health` (liveness) trả lời câu hỏi "process còn sống không", không đạt thì nền tảng restart; `/ready` (readiness) trả lời câu hỏi "nhận traffic được chưa", không đạt thì load balancer tạm ngừng gửi request vào.
- **Graceful shutdown:** nhận SIGTERM thì ngừng nhận request mới, xử lý xong request đang chạy, đóng kết nối, rồi mới thoát. Nhờ vậy deploy hoặc scale không làm người dùng gặp lỗi.

---

## Part 2: Docker

### Exercise 2.1: Dockerfile questions

File: `02-docker/develop/Dockerfile`

1. **Base image:** `python:3.11` (dòng 8), bản Python full (khoảng 1 GB), có sẵn compiler, git và nhiều thư viện C.
2. **Working directory:** `/app` (dòng 11). Các lệnh `COPY`, `RUN`, `CMD` phía sau chạy tương đối từ thư mục này.
3. **Vì sao `COPY requirements.txt` trước:** để tận dụng layer cache. Mỗi lệnh tạo một layer, và khi build lại Docker chỉ build lại từ layer đầu tiên có thay đổi. `requirements.txt` hiếm khi đổi, còn code đổi thường xuyên, nên đặt `COPY requirements.txt` + `pip install` trước `COPY app.py` thì sửa code không phải cài lại dependencies.
4. **`CMD` và `ENTRYPOINT`:** `CMD` là lệnh mặc định, bị thay hẳn khi truyền lệnh khác lúc `docker run` (vd `docker run my-agent:develop bash`). `ENTRYPOINT` là lệnh cố định: tham số của `docker run` được nối vào sau nó, chỉ thay được bằng `--entrypoint`. Hay dùng kết hợp: `ENTRYPOINT ["python"]` + `CMD ["app.py"]`.

Ghi chú: build context là gốc repo (`.`), nên Docker dùng `.dockerignore` ở gốc repo (có loại trừ `.venv/`, `.env`); file `02-docker/develop/.dockerignore` không có tác dụng với lệnh build này.

### Exercise 2.2: Build và run

```text
$ docker build -f 02-docker/develop/Dockerfile -t my-agent:develop .
$ docker run -d --rm --name cp2-develop -p 8000:8000 my-agent:develop

$ curl -i -X POST "http://localhost:8000/ask?question=What%20is%20Docker"
HTTP/1.1 200 OK
{"answer":"Container là cách đóng gói app để chạy ở mọi nơi. Build once, run anywhere!"}

$ curl -i http://localhost:8000/health
HTTP/1.1 200 OK
{"status":"ok","uptime_seconds":2.3,"container":true}

$ docker exec cp2-develop whoami
root
```

- Bản develop nhận `question` qua query string; gửi JSON body (lệnh trong `CODE_LAB.md`) trả 422.
- Debug container: `docker logs cp2-develop` xem log uvicorn, `docker exec cp2-develop whoami` chạy lệnh bên trong container.
- Vấn đề: không có `USER` nên app chạy bằng `root` (build cũng cảnh báo `Running pip as the 'root' user`).
- Log ghi request đến từ `172.17.0.1`: gateway của mạng `bridge` mặc định. `-p 8000:8000` chuyển tiếp cổng host vào container, nên app phải bind `0.0.0.0`.

### Exercise 2.3: Multi-stage build và image size

File: `02-docker/production/Dockerfile`

- **Stage 1 (`builder`, dòng 16–29):** từ `python:3.11-slim`, cài `gcc`, `libpq-dev`, rồi `pip install --user` toàn bộ dependencies vào `/root/.local`. Image này không dùng để deploy.
- **Stage 2 (`runtime`, dòng 36–72):** từ một `python:3.11-slim` mới, tạo user `appuser` (non-root), `COPY --from=builder /root/.local` sang, copy `main.py` + `utils/`, `USER appuser`, khai báo `HEALTHCHECK` gọi `/health`, chạy `uvicorn ... --workers 2`.
- **Vì sao nhỏ hơn:**
  1. Base `python:3.11-slim` thay cho `python:3.11` full (đây là phần giảm nhiều nhất).
  2. Công cụ build (`gcc`, header file) chỉ nằm ở stage 1 và bị bỏ lại; stage 2 chỉ nhận những gì được `COPY --from=builder`.
  3. Dọn cache trong cùng layer: `rm -rf /var/lib/apt/lists/*`, `pip --no-cache-dir`.
- Ghi chú: `fastapi` và `uvicorn` có sẵn wheel nên `gcc` thực ra không cần ở bài này; multi-stage có tác dụng rõ hơn khi có package phải compile.

Số đo (`docker images`, `docker image inspect -f '{{.Size}}'`):

| Image | `docker images` | Bytes |
|---|---|---|
| `my-agent:develop` | 1.15 GB | 1,154,311,927 |
| `my-agent:advanced` | 163 MB | 162,882,434 |

- **Giảm:** (1,154,311,927 − 162,882,434) / 1,154,311,927 × 100 = **85.9%** (image production bằng khoảng 1/7 image develop).
- Mức giảm lớn hơn 50–70% vì bản develop dùng base full `python:3.11`, không phải `slim`.

### Exercise 2.4: Docker Compose stack

File: `02-docker/production/docker-compose.yml`, `nginx/nginx.conf`

```text
  Client ──▶ host :80
               │
  ┌────────────┼──────── network "internal" (bridge) ─────────────┐
  │            ▼                                                   │
  │   nginx (nginx:alpine)                                         │
  │     │  proxy_pass http://agent_backend → agent:8000            │
  │     ▼                                                          │
  │   agent (build từ Dockerfile, target runtime)                  │
  │     ├── REDIS_URL  = redis://redis:6379/0  ──▶ redis  :6379    │
  │     └── QDRANT_URL = http://qdrant:6333    ──▶ qdrant :6333    │
  │                                                                │
  │   volumes: redis_data, qdrant_data                             │
  └────────────────────────────────────────────────────────────────┘
```

- **Services được start:** `nginx` (reverse proxy), `agent` (FastAPI), `redis` (cache/session/rate limit), `qdrant` (vector DB cho RAG).
- **Cách giao tiếp:** cùng network `internal`; Docker có DNS nội bộ nên các service gọi nhau bằng tên service (`agent:8000`, `redis:6379`). Chỉ `nginx` publish cổng ra host (`80:80`); `agent` không có `ports:` nên bên ngoài chỉ vào được qua Nginx.
- **Thứ tự khởi động:** `agent` có `depends_on` với `condition: service_healthy`, nên chờ `redis` và `qdrant` healthy mới start; `nginx` start sau `agent`.
- **Nginx bật:** reverse proxy, rate limit 10 req/s theo IP (`limit_req`, trả 429), security headers, `server_tokens off`, timeout 60s. Không có HTTPS dù có map cổng 443 (không có `listen 443 ssl`).
- **Ghi chú:** comment ghi "2 replicas" nhưng file không cấu hình replicas (chỉ 1 agent); `main.py` không kết nối Redis/Qdrant, các URL chỉ minh hoạ kiến trúc.

Chạy (cần `touch .env.local` trước):

```text
$ docker compose -p k5-day14-docker up -d --build
$ docker compose -p k5-day14-docker ps
agent   Up 35 seconds (healthy)
nginx   Up 35 seconds
qdrant  Up 45 seconds (healthy)
redis   Up 45 seconds (healthy)

$ curl -i http://localhost/health
HTTP/1.1 200 OK
Server: nginx
X-Frame-Options: DENY
X-Content-Type-Options: nosniff
X-XSS-Protection: 1; mode=block
{"status":"ok","uptime_seconds":30.7,"version":"2.0.0","timestamp":"2026-11-26T08:02:04.187670"}

$ curl -i -X POST http://localhost/ask -H "Content-Type: application/json" -d '{"question": "Explain microservices"}'
HTTP/1.1 200 OK
Server: nginx
{"answer":"Đây là câu trả lời từ AI agent (mock). Trong production, đây sẽ là response từ OpenAI/Anthropic."}

$ curl -m 3 http://localhost:8000/health
(không kết nối được: agent không publish cổng, chỉ vào được qua Nginx)

$ docker compose -p k5-day14-docker down
```

Header `Server: nginx` và các security header cho thấy request đi qua Nginx trước khi tới agent.

---

## Part 3: Cloud Deployment

Lớp K5 deploy chính agent Part 6 (`06-lab-complete/`), chi tiết trong [DEPLOYMENT.md](DEPLOYMENT.md).

### Exercise 3.1: Railway deployment

- **URL:** https://agent-production-218f5aad.up.railway.app
- **Screenshot:** [dashboard](screenshots/dashboard.png), [running](screenshots/running.png), [test](screenshots/test.png)
- **Các bước:** `railway init --name day14-agent` → `railway add --database redis` → tạo service `agent` với biến `AGENT_API_KEY` (ngẫu nhiên), `REDIS_URL=${{Redis.REDIS_URL}}`, `ENVIRONMENT=production`, `RATE_LIMIT_PER_MINUTE=10`, `DAILY_BUDGET_USD=1.0` → `railway up --service agent` (Railway build từ `Dockerfile`, healthcheck `/health`) → `railway domain`.
- **4 lệnh tự kiểm:** `/health` 200, `/ready` 200 (`{"ready":true,"redis":"ok"}`), `/ask` không key 401, có key 200.
- **Quan sát:** log JSON của app được Railway tự tách thành các trường (`event="request" path="/health" status=200 ms=1.7`). Railway CLI 5.75 cảnh báo `railway.toml` (Config as Code) đã deprecated, file hiện có còn dùng được tới 2026-12-01; giữ nguyên vì script chấm kiểm tra `railway.toml`.

### Nền tảng còn lại: so sánh `railway.toml` với `render.yaml`

File: `06-lab-complete/railway.toml`, `06-lab-complete/render.yaml`

| | `railway.toml` | `render.yaml` |
|---|---|---|
| Phạm vi | Cấu hình build/deploy của **một service** | **Blueprint** mô tả cả hạ tầng: web service + Key Value (Redis) |
| Build | `builder = "DOCKERFILE"`, `dockerfilePath` | `runtime: docker`, `rootDir: 06-lab-complete`, `dockerfilePath`, `dockerContext` (tính từ `rootDir`) |
| Healthcheck | `healthcheckPath = "/health"`, `healthcheckTimeout` | `healthCheckPath: /health` |
| Redis | Không khai báo trong file; tạo bằng `railway add --database redis` | Khai báo luôn `type: keyvalue` (bắt buộc `ipAllowList`) |
| Biến môi trường / secret | Không có trong file; đặt trên dashboard/CLI, `REDIS_URL` dùng biến tham chiếu `${{Redis.REDIS_URL}}` | Khai báo trong file: `AGENT_API_KEY` dùng `generateValue: true` (Render tự sinh), `REDIS_URL` lấy từ `fromService`, biến thường ghi `value` |
| Restart | `restartPolicyType = "ON_FAILURE"`, `restartPolicyMaxRetries` | Render tự quản lý |
| Định dạng | TOML | YAML |

**Vì sao khác nhau:** Railway coi file config là cấu hình cho từng service, còn hạ tầng (database, biến, liên kết giữa service) tạo bằng dashboard/CLI. Render Blueprint theo kiểu Infrastructure as Code: một file mô tả toàn bộ service, database và biến, nên tạo lại được cả hệ thống từ repo. Cả hai đều không ghi giá trị secret thật vào file. `render.yaml` chưa deploy thật; khi dùng cần đặt Blueprint path là `06-lab-complete/render.yaml` vì Render mặc định tìm file ở gốc repo.

### Exercise 3.3: Cloud Run (đọc `cloudbuild.yaml`, `service.yaml`)

Pipeline Cloud Build chạy 4 bước nối tiếp nhau (mỗi bước `waitFor` bước trước): **test** (`python:3.11-slim`, cài requirements + pytest, chạy `pytest tests/`; test fail thì dừng) → **build** image Docker gắn 2 tag `$COMMIT_SHA` và `latest`, dùng `--cache-from latest` để tận dụng layer cache → **push** cả hai tag lên `gcr.io/$PROJECT_ID/ai-agent` → **deploy** bằng `gcloud run deploy` image theo `$COMMIT_SHA` lên region `asia-southeast1` (public, 1–10 instance, 512Mi/1 CPU, timeout 60s, `ENVIRONMENT=production`, `OPENAI_API_KEY` lấy từ Secret Manager). `service.yaml` mô tả cùng service theo kiểu Knative: `minScale: 1` để tránh cold start, `maxScale: 10`, `containerConcurrency: 80`, secret `AGENT_API_KEY`/`OPENAI_API_KEY` lấy từ Secret Manager, `livenessProbe` gọi `/health` và `startupProbe` gọi `/ready`.

---

## Part 4: API Security

### Exercise 4.1: API Key authentication

File: `04-api-gateway/develop/app.py`

- **Key được check ở đâu:** trong hàm `verify_api_key` (dòng 39–54), đọc header `X-API-Key` qua `APIKeyHeader(name="X-API-Key", auto_error=False)` (dòng 36). Hàm được gắn vào endpoint bằng dependency injection: `_key: str = Depends(verify_api_key)` (dòng 70), nên FastAPI tự chạy nó trước khi vào `/ask`. Muốn bảo vệ thêm endpoint khác chỉ cần thêm `Depends(...)`.
- **Sai key thì sao:** raise `HTTPException`. Thiếu key (`if not api_key`, dòng 44) → **401**; sai key (`if api_key != API_KEY`, dòng 49) → **403**.
- **Rotate key:** key đọc từ biến môi trường `AGENT_API_KEY` (dòng 35), nên rotate = đổi giá trị biến rồi restart app (`os.getenv` chỉ chạy lúc khởi động), không phải sửa code. Trên Railway/Render: sửa biến trong dashboard, nền tảng tự deploy lại. Muốn không làm gián đoạn client thì cho key cũ và key mới cùng hợp lệ một thời gian rồi mới bỏ key cũ.
- **Anti-pattern:** dòng 91–92 in API key ra log lúc startup.

Test (`AGENT_API_KEY=secret-key-123 python app.py`):

```text
$ curl -i -X POST http://localhost:8000/ask -H "Content-Type: application/json" -d '{"question": "Hello"}'
HTTP/1.1 401 Unauthorized
{"detail":"Missing API key. Include header: X-API-Key: <your-key>"}

$ curl -i -X POST http://localhost:8000/ask -H "X-API-Key: wrong-key" -H "Content-Type: application/json" -d '{"question": "Hello"}'
HTTP/1.1 403 Forbidden
{"detail":"Invalid API key."}

$ curl -i -X POST http://localhost:8000/ask -H "X-API-Key: ***" -H "Content-Type: application/json" -d '{"question": "Hello"}'
HTTP/1.1 200 OK
{"question":"Hello","answer":"Đây là câu trả lời từ AI agent (mock). Trong production, đây sẽ là response từ OpenAI/Anthropic."}
```

### Exercise 4.2: JWT authentication

File: `04-api-gateway/production/auth.py`

- **Luồng JWT:**
  1. `POST /auth/token` với username/password → `authenticate_user` (dòng 70–75) so với `DEMO_USERS`; sai → 401.
  2. `create_token` (dòng 35–43) tạo payload `sub` (username), `role`, `iat` (thời điểm cấp), `exp` (hết hạn sau 60 phút), rồi **ký** bằng `SECRET_KEY` với HS256. Payload không bị mã hoá (chỉ base64, ai cũng đọc được), chữ ký chỉ đảm bảo payload không bị sửa.
  3. Client gửi `Authorization: Bearer <token>`. `verify_token` (dòng 46–67) gọi `jwt.decode`: tính lại chữ ký và kiểm tra `exp`. Server không lưu token nào (stateless), không cần tra DB mỗi request.
  4. Thiếu token → 401; token hết hạn → 401; token bị sửa hoặc sai chữ ký → 403.
- **Anti-pattern:** `JWT_SECRET` có giá trị mặc định ghi cứng (dòng 22), quên đặt env thì ai đọc code cũng ký được token admin; mật khẩu demo để dạng plain text (dòng 27–30), thực tế phải lưu hash (bcrypt) trong DB.

Test (tài khoản `student` / `demo123`, token đã che):

```text
$ curl -i -X POST http://localhost:8000/auth/token -H "Content-Type: application/json" -d '{"username":"student","password":"wrong"}'
HTTP/1.1 401 Unauthorized
{"detail":"Invalid credentials"}

$ curl -s -X POST http://localhost:8000/auth/token -H "Content-Type: application/json" -d '{"username":"student","password":"demo123"}'
{"access_token":"eyJhbGciO…<redacted>","token_type":"bearer","expires_in_minutes":60,...}

$ curl -i -X POST http://localhost:8000/ask -H "Content-Type: application/json" -d '{"question":"Hello"}'
HTTP/1.1 401 Unauthorized
{"detail":"Authentication required. Include: Authorization: Bearer <token>"}

$ curl -i -X POST http://localhost:8000/ask -H "Authorization: Bearer abc.def.ghi" -H "Content-Type: application/json" -d '{"question":"Hello"}'
HTTP/1.1 403 Forbidden
{"detail":"Invalid token."}
```

### Exercise 4.3: Rate limiting

File: `04-api-gateway/production/rate_limiter.py`

- **Algorithm:** sliding window. Mỗi user có một `deque` chứa timestamp các request (dòng 27). Mỗi lần check, `popleft()` bỏ các timestamp đã quá 60 giây (dòng 39–40, FIFO), rồi đếm số còn lại. Vì lưu từng timestamp nên chính xác hơn là *sliding window log* (docstring ghi "counter").
- **Chặn thế nào:** `remaining = max_requests - len(window)` (dòng 42); `if len(window) >= self.max_requests` (dòng 45, tương đương `remaining <= 0`) → 429 kèm header `Retry-After` tính từ timestamp cũ nhất. Kiểm tra trước, `append` sau (dòng 65), nên request bị chặn không bị tính vào lượt.
- **Limit:** user 10 req/phút, admin 100 req/phút (dòng 86–87).
- **Admin bypass:** admin không bỏ qua hẳn mà dùng limiter riêng có mức cao hơn: `limiter = rate_limiter_admin if role == "admin" else rate_limiter_user` (`app.py` dòng 141), `role` lấy từ payload JWT.
- **Hạn chế:** state nằm trong RAM; restart là mất, chạy nhiều instance thì mỗi bản đếm riêng (3 instance → user được 30 req/phút). Production cần Redis.

Test: vòng lặp 20 request với token của `student`:

```text
request 1: 200 ... "usage":{"requests_remaining":9, ...}
...
request 10: 200 ... "usage":{"requests_remaining":0, ...}

request 11:
HTTP/1.1 429 Too Many Requests
x-ratelimit-limit: 10
x-ratelimit-remaining: 0
x-ratelimit-reset: 1795681462
retry-after: 55
{"detail":{"error":"Rate limit exceeded","limit":10,"window_seconds":60,"retry_after_seconds":55}}

request 12–20: 429 (retry_after_seconds giảm dần 55 → 51)
```

### Exercise 4.4: Cost guard

File: `04-api-gateway/production/cost_guard.py`

- **Tính chi phí:** `input_tokens / 1000 × $0.00015 + output_tokens / 1000 × $0.0006` (dòng 20–21, 34–36); giá output đắt gấp 4 lần input.
- **Hai lớp ngân sách:**
  - Tổng toàn hệ thống vượt $10/ngày → **503** (dòng 68–73), cả dịch vụ tạm dừng.
  - Một user vượt $1/ngày → **402** Payment Required (dòng 76–85).
  - User dùng ≥ 80% → chỉ `logger.warning`, không chặn (dòng 88–91).
- **Kiểm tra trước, ghi sau:** `check_budget` chạy trước khi gọi LLM, `record_usage` chạy sau (`app.py` dòng 145, 153), vì trước khi gọi chưa biết số token output. Hệ quả: request cuối có thể vượt ngân sách một chút; truyền thêm chi phí ước tính vào `check_budget` (như lời giải trong `CODE_LAB.md`) sẽ chặn sớm hơn.
- **Reset theo ngày không cần cron:** `_get_record` (dòng 53–58) so `record.day` với ngày hiện tại, khác ngày thì tạo record mới.
- **Lỗi tìm thấy:**
  - `_global_today` (dòng 50) không bao giờ được so sánh lại, nên `_global_cost` không reset: chạm $10 một lần thì 503 mãi tới khi restart.
  - `time.strftime` dùng giờ máy nhưng response ghi `"resets_at": "midnight UTC"`.
  - `app.py` trả `"budget_remaining_usd": usage.total_cost_usd`, tức là số đã tiêu chứ không phải số còn lại.
  - Giá token và ngân sách ghi cứng trong code: không phải lỗi bảo mật (không phải secret) nhưng khó bảo trì, nên đọc từ config/env.
- **Bản dùng Redis (theo đề):** key `budget:<user_id>:<YYYY-MM>`, đọc số đã tiêu, nếu `current + estimated_cost > 10` thì trả False (→ 402), ngược lại `INCRBYFLOAT` cộng chi phí và `EXPIRE` khoảng 32 ngày để key tự xoá sang tháng mới. State nằm trong Redis nên nhiều instance dùng chung và không mất khi restart.

Usage sau 10 request (`GET /me/usage`):

```text
{"user_id":"student","date":"2026-11-26","requests":10,"input_tokens":40,"output_tokens":304,"cost_usd":0.000188,"budget_usd":1.0,"budget_remaining_usd":0.999812,"budget_used_pct":0.0}
```

Rate limit bảo vệ **tốc độ** (chống spam, quá tải), cost guard bảo vệ **tiền** (chặn khi tổng chi phí vượt ngân sách, kể cả khi gọi chậm). Cần cả hai: một user gọi đều 10 req/phút suốt ngày vẫn qua rate limit nhưng có thể làm cháy ngân sách.

---

## Part 5: Scaling & Reliability

### Exercise 5.1: Health checks

File: `05-scaling-reliability/develop/app.py`

| Endpoint | Câu hỏi nó trả lời | Khi fail thì |
|---|---|---|
| `GET /health` (dòng 104–144) | **Liveness:** process còn sống không? | Nền tảng **restart** container |
| `GET /ready` (dòng 147–168) | **Readiness:** sẵn sàng nhận traffic chưa? | Load balancer **ngừng gửi request** vào instance này (không restart) |

- `/ready` trả 503 khi `_is_ready = False`: trước khi startup xong (dòng 49) và từ lúc bắt đầu shutdown (dòng 55).
- `/health` chỉ kiểm tra RAM; RAM > 90% thì trả `"degraded"` nhưng vẫn là 200. Liveness không nên fail vì lý do bên ngoài process, nếu không nền tảng sẽ restart liên tục mà không giải quyết được gì.
- Bản này `/ready` không kiểm tra Redis/DB; bản production (`production/app.py` dòng 208–215) có `_redis.ping()` và trả 503 khi mất Redis.

```text
$ curl -i http://localhost:8000/health
HTTP/1.1 200 OK
{"status":"ok","uptime_seconds":4.5,"version":"1.0.0","environment":"development","timestamp":"2026-11-26T08:28:23.428132+00:00","checks":{"memory":{"status":"ok","used_percent":5.4}}}

$ curl -i http://localhost:8000/ready
HTTP/1.1 200 OK
{"ready":true,"in_flight_requests":1}
```

(`in_flight_requests: 1` là chính request `/ready` đang hỏi, do middleware đếm cả nó.)

### Exercise 5.2: Graceful shutdown

Nhận SIGTERM thì phải làm 4 việc. Trong `develop/app.py` không có dòng nào viết rõ cả 4 việc, vì phần lớn do uvicorn làm:

| Việc | Ai làm | Ở đâu |
|---|---|---|
| 1. Ngừng nhận request mới | uvicorn đóng socket nghe | Thêm: `_is_ready = False` (dòng 55) để `/ready` trả 503 |
| 2. Xử lý xong request đang chạy | uvicorn chờ tối đa 30 giây | `timeout_graceful_shutdown=30` (dòng 198) |
| 3. Đóng kết nối | uvicorn đóng kết nối HTTP; đóng DB/Redis là việc của app, đặt sau `yield` trong `lifespan` | dòng 54–66 (bản này chỉ ghi log) |
| 4. Thoát | uvicorn kết thúc sau lifespan shutdown, exit code 0 | — |

- `lifespan` (dòng 41–66) là async context manager: code trước `yield` chạy một lần khi process khởi động, `yield` là quãng app phục vụ request, code sau `yield` chạy khi server được lệnh tắt. Chạy 1 lần cho mỗi process (mỗi worker), không chạy lại cho mỗi request.
- `handle_sigterm` (dòng 175–187) chỉ ghi log. uvicorn tạm giữ SIGTERM để tự tắt êm, tắt xong mới trả lại và phát lại tín hiệu, nên log của handler này xuất hiện **sau cùng**. Việc dọn dẹp quan trọng nên đặt sau `yield` trong `lifespan`, không đặt trong signal handler.

Test: gửi `POST /ask?question=Long%20task`, 30 ms sau gửi `kill -TERM` vào server.

```text
[curl] HTTP 200, time 2.913144s          <- request đang chạy vẫn hoàn thành
server exit code: 0
request mới sau khi tắt: không kết nối được

INFO:     Shutting down                                 <- 1. nhận SIGTERM, ngừng nhận request mới
INFO:     127.0.0.1:42726 - "POST /ask?question=Long%20task HTTP/1.1" 200 OK   <- 2. request đang chạy vẫn xong
INFO:     Waiting for application shutdown.             <- 3. chạy code sau yield
... INFO 🔄 Graceful shutdown initiated...
... INFO ✅ Shutdown complete
INFO:     Application shutdown complete.
INFO:     Finished server process [3039]                <- 4. thoát
... INFO Received signal 15 — uvicorn will handle graceful shutdown
```

Dòng `Shutting down` đứng trước dòng `POST /ask ... 200 OK`: uvicorn đã nhận lệnh tắt nhưng vẫn chờ request đó xong. Vòng chờ `_in_flight_requests` trong `lifespan` (dòng 61–64) không in dòng `Waiting for ...` nào, vì tới lúc đó uvicorn đã chờ xong; vòng chờ này thừa (và còn dùng `time.sleep` chặn event loop).

### Exercise 5.3: Stateless design

File: `05-scaling-reliability/production/app.py`

- **Anti-pattern:** `_memory_store: dict = {}` (dòng 44), state nằm trong RAM của từng instance. Vấn đề chính không chỉ là restart mất dữ liệu, mà là khi chạy nhiều instance: request 1 rơi vào A nên history chỉ có ở A; request 2 được Nginx chia sang B, B không có history đó nên "quên" cuộc trò chuyện.
- **Cách làm stateless:** mỗi session là một key `session:<session_id>` trong Redis (JSON `{"history": [...]}`), ghi bằng `setex` với TTL 1 giờ (dòng 59–65), đọc bằng `get` (dòng 68–73). Client gửi kèm `session_id` mỗi request; instance nào nhận cũng tra Redis ra đủ history. Không có biến nào giữ state giữa các request, nên instance nào cũng phục vụ được mọi session.
- **Vì sao không dùng sticky session** (load balancer luôn gửi một user về cùng instance): instance chết thì mất session, tải bị lệch, scale/deploy làm xáo trộn bảng gán.
- **Redis cũng là điểm yếu (single point of failure):**
  - Redis chết lúc đang chạy: `/chat` lỗi 500, `/ready` trả 503 (dòng 210–213) nên load balancer ngừng gửi request; mọi instance cùng 503 → cả dịch vụ ngừng. Cần Redis có replica/failover (Sentinel, managed Redis).
  - Redis không có lúc khởi động: app lặng lẽ chuyển sang `_memory_store` (dòng 42–44), chỉ ghi log `In-memory ⚠️`, nên mất stateless mà không báo lỗi. Nên fail rõ ràng (không khởi động hoặc `/ready` trả 503) thay vì âm thầm chuyển sang RAM.
- **Lỗi tìm thấy khi đọc code:**
  - Race condition: `append_to_history` (dòng 76–91) đọc → sửa → ghi đè cả danh sách. Hai request cùng session tới hai instance gần như cùng lúc thì bản ghi sau đè mất message của bản trước. Sửa bằng lệnh atomic của Redis: `RPUSH` + `LTRIM` trên Redis list, đọc bằng `LRANGE`.
  - `turn` bị lệch 1: `history` đọc lại sau khi đã thêm câu hỏi hiện tại, rồi còn `+ 1`, nên lượt đầu báo `turn: 2` (đã xác nhận ở Exercise 5.4). Sửa: bỏ `+ 1`, hoặc lưu bộ đếm riêng bằng `HINCRBY` (O(1), atomic, vẫn đúng khi history bị cắt còn 20 message).

### Exercise 5.4: Load balancing

```text
$ cd 05-scaling-reliability/production && touch .env.local
$ docker compose -p k5-day14-scaling up -d --build --scale agent=3
k5-day14-scaling-agent-1  Up 28 seconds (healthy)
k5-day14-scaling-agent-2  Up 27 seconds (healthy)
k5-day14-scaling-agent-3  Up 28 seconds (healthy)
k5-day14-scaling-nginx-1  Up 27 seconds
k5-day14-scaling-redis-1  Up 39 seconds (healthy)
```

10 request `POST http://localhost:8080/chat`:

```text
req 1: 200 upstream=172.22.0.3:8000 served_by=instance-3a7b76 storage=redis turn=2
req 2: 200 upstream=172.22.0.5:8000 served_by=instance-6c18fb storage=redis turn=2
req 3: 200 upstream=172.22.0.4:8000 served_by=instance-c9c9f5 storage=redis turn=2
req 4: 200 upstream=172.22.0.3:8000 served_by=instance-3a7b76 storage=redis turn=2
req 5: 200 upstream=172.22.0.5:8000 served_by=instance-6c18fb storage=redis turn=2
req 6: 200 upstream=172.22.0.4:8000 served_by=instance-c9c9f5 storage=redis turn=2
req 7: 200 upstream=172.22.0.3:8000 served_by=instance-3a7b76 storage=redis turn=2
req 8: 200 upstream=172.22.0.5:8000 served_by=instance-6c18fb storage=redis turn=2
req 9: 200 upstream=172.22.0.4:8000 served_by=instance-c9c9f5 storage=redis turn=2
req 10: 200 upstream=172.22.0.3:8000 served_by=instance-3a7b76 storage=redis turn=2
```

- 3 instance được start, cả 3 log `✅ Connected to Redis`, `Storage: Redis ✅`.
- Nginx chia round-robin đều đặn (.3 → .5 → .4 → ...), tỉ lệ 4/3/3; `docker compose -p k5-day14-scaling logs agent` cũng cho thấy mỗi agent nhận 3–4 request `POST /chat`.
- Cách Nginx thấy 3 instance: `upstream` chỉ khai báo `server agent:8000`, DNS nội bộ của Docker trả về 3 IP cho tên `agent`. Nginx chỉ resolve lúc khởi động, nên scale thêm sau khi Nginx đã chạy thì phải restart Nginx.
- Mọi request trong log agent đến từ `172.22.0.6` (IP của Nginx), nên `nginx.conf` gửi kèm `X-Real-IP`.

**Thử tắt 1 instance** (`docker stop k5-day14-scaling-agent-1`, IP `172.22.0.4`) rồi gửi 6 request (curl `-m 15`):

```text
req 1: 200 upstream=172.22.0.5:8000 served_by=instance-6c18fb
req 2: (không có response sau 15s)
req 3: 200 upstream=172.22.0.3:8000 served_by=instance-3a7b76
req 4: 200 upstream=172.22.0.5:8000 served_by=instance-6c18fb
req 5: (không có response sau 15s)
req 6: 200 upstream=172.22.0.3:8000 served_by=instance-3a7b76
```

- Traffic vẫn tới 2 instance còn sống, nhưng các request đến lượt instance đã chết bị treo: Nginx vẫn gửi vào IP `.4`, và `proxy_next_upstream error timeout` chỉ chuyển sang instance khác sau khi kết nối timeout (mặc định `proxy_connect_timeout` 60s). Nginx chỉ đánh dấu `.4` hỏng trong `fail_timeout` mặc định 10s nên request 5 lại dính.
- Failover có nhưng chậm. Sửa: đặt `proxy_connect_timeout 2s;` và chỉnh `max_fails` / `fail_timeout`. Trên production, orchestrator dùng readiness probe để bỏ instance khỏi danh sách nhận traffic trước khi request bị gửi vào.

### Exercise 5.5: Test stateless

```text
$ python test_stateless.py
Session ID: 171c711d-cd79-45ce-9c0f-90c8227b63be

Request 1: [instance-6c18fb]   Q: What is Docker?
Request 2: [instance-c9c9f5]   Q: Why do we need containers?
Request 3: [instance-3a7b76]   Q: What is Kubernetes?
Request 4: [instance-6c18fb]   Q: How does load balancing work?
Request 5: [instance-c9c9f5]   Q: What is Redis used for?

Total requests: 5
Instances used: {'instance-6c18fb', 'instance-3a7b76', 'instance-c9c9f5'}
✅ All requests served despite different instances!

--- Conversation History ---
Total messages: 10
  [user]: What is Docker?...
  [assistant]: Container là cách đóng gói app để chạy ở mọi nơi. Build once...
  ...
  [user]: What is Redis used for?...
  [assistant]: Agent đang hoạt động tốt! (mock response) Hỏi thêm câu hỏi đ...

✅ Session history preserved across all instances via Redis!

$ docker compose -p k5-day14-scaling down
```

**Giải thích (5.5):** 5 câu cùng một `session_id` được Nginx chia cho cả 3 instance, nhưng history đọc lại đủ 10 message (5 user + 5 assistant) đúng thứ tự. Mỗi instance đều đọc/ghi cùng key `session:<id>` trong Redis, không giữ gì trong RAM của mình, nên request rơi vào instance nào cũng tiếp tục được cuộc trò chuyện. Script không tự tắt instance nào; phần tắt instance đã thử riêng ở Exercise 5.4.

---

## Part 6: Final Project

Chạy trong `06-lab-complete/` (WSL2, `os.name == "posix"`, Docker 28.4.0): `python check_production_ready.py --redis-url redis://127.0.0.1:6390/0` (Redis tạm `redis:7-alpine`).

```text
================================================================
  📋 Checklist Deliverable
     ✅ Dockerfile (multi-stage, < 500 MB)
     ✅ docker-compose.yml (agent + redis)
     ✅ .dockerignore
     ✅ Health check endpoint (GET /health)
     ✅ Readiness endpoint (GET /ready)
     ✅ API Key authentication
     ✅ Rate limiting
     ✅ Cost guard
     ✅ Config từ environment variables
     ✅ Structured logging
     ✅ Graceful shutdown
     ✅ Public URL ready (Railway / Render config)
----------------------------------------------------------------
  Result: 12/12 tiêu chí đạt · 43/43 checks passed
  🎉 PASS 12/12 — PRODUCTION READY! Deploy nào!
================================================================
```

Một số con số từ lần chạy: image 183 MB, build 22s; 429 sau đúng 5 request (`RATE_LIMIT_PER_MINUTE=5`) và restart agent vẫn 429 (state trong Redis); Redis mất kết nối → `/ready` 503, `/health` 200; budget 0.000001 USD → 402 ở request thứ 1; SIGTERM lúc đang có request → request vẫn 200, exit code 0; `docker stop` → exit code 0 trong 1.2s; 17 dòng log JSON hợp lệ.

**Thiết kế chính:**

| File | Làm gì |
|---|---|
| `app/config.py` | Dataclass `Settings` đọc env bằng `default_factory`; `__post_init__` báo lỗi nếu production thiếu `AGENT_API_KEY` |
| `app/redis_client.py` | Một client Redis dùng chung, không kết nối lúc import, timeout 1s; `redis_healthy()` cho `/ready` |
| `app/auth.py` | `APIKeyHeader(auto_error=False)` + `secrets.compare_digest`; thiếu, sai hoặc server chưa đặt key → 401 |
| `app/rate_limiter.py` | Sliding window bằng Redis sorted set (ZREMRANGEBYSCORE → ZADD → ZCARD → EXPIRE trong một transaction); vượt → 429 + `Retry-After`; tên key là hash của API key |
| `app/cost_guard.py` | Tổng chi phí theo ngày UTC ở key `cost:daily:<YYYY-MM-DD>`, cộng bằng `INCRBYFLOAT` (atomic), TTL 2 ngày; vượt `DAILY_BUDGET_USD` → 402 |
| `app/main.py` | `JsonFormatter` (mỗi dòng log một JSON, `force=True`), middleware log mỗi request (path, status, ms), `/health` không gọi Redis, `/ready` gọi Redis, `/ask` theo thứ tự 401 → 429 → 402 → LLM → ghi chi phí; Redis lỗi giữa chừng → 503, lỗi khác → 500 không lộ stack trace; `lifespan` đóng Redis khi tắt, không tự đăng ký signal handler |
| `Dockerfile` | Multi-stage (venv ở builder), `python:3.11-slim`, user `app` non-root, `HEALTHCHECK` bằng `python -c`, `CMD ["sh","-c","exec uvicorn ... --port ${PORT:-8000} --workers 2"]` để vừa đọc `PORT` vừa để uvicorn là PID 1 |
| `docker-compose.yml` | `agent` (build) + `redis:7-alpine` có healthcheck, `depends_on: condition: service_healthy`, Redis `--appendonly yes` + volume |
| `railway.toml` / `render.yaml` | Railway: builder `DOCKERFILE`, `healthcheckPath = "/health"`; Render: web docker + Key Value, `AGENT_API_KEY` dùng `generateValue` |

Test: `06-lab-complete/tests/` có 28 test pytest (config, Redis client, auth, rate limiter, cost guard, các endpoint, trường hợp Redis chết), chạy bằng `python -m pytest tests -q` với Redis test ở `TEST_REDIS_URL`.

---

## AI log

| Part | Hỏi AI gì | Nhận được gì | Tự sửa / tự kiểm tra thế nào |
|---|---|---|---|
| Part 1 | Dùng Claude Code đọc `develop/app.py`, `production/app.py`, `config.py`; tìm anti-pattern và soạn bảng so sánh | Danh sách 9 anti-pattern kèm số dòng, bảng so sánh, giải thích vì sao log JSON của bản production không hiện | Đối chiếu từng số dòng trong code; tự chạy cả 2 bản và gọi curl, các output ở trên lấy từ lần chạy thật |
| Part 2 | Dùng Claude Code giải thích Dockerfile develop/production, multi-stage, compose + Nginx; build image, chạy stack và đo dung lượng | Câu trả lời Exercise 2.1, 2.3, sơ đồ stack, cách tính % giảm | Số MB lấy từ `docker images` / `docker image inspect` trên máy mình; tự đối chiếu số dòng trong Dockerfile, `docker-compose.yml`, `nginx.conf`; các output curl lấy từ lần chạy thật |
| Part 4 | Tự đọc code và trả lời 4.1–4.4 trước, rồi nhờ Claude Code chấm và bổ sung; nhờ chạy test 401/403/200/429 | Bổ sung: 403 khi sai key, JWT là ký chứ không mã hoá, sliding window log, các lỗi trong `cost_guard.py` | Đối chiếu số dòng trong `app.py`, `auth.py`, `rate_limiter.py`, `cost_guard.py`; output curl lấy từ lần chạy thật, token đã che |
| Part 5 | Tự đọc `lifespan`, `_memory_store` và hỏi về sticky session, race condition, Redis chết thì sao; nhờ Claude Code giải thích, chạy test SIGTERM, stack 3 instance, `test_stateless.py`, thử tắt 1 instance | Bảng 4 việc khi shutdown, cách Redis giữ state, 2 lỗi (race condition, `turn` lệch 1), failover chậm do timeout 60s | Đối chiếu số dòng trong `develop/app.py`, `production/app.py`, `nginx.conf`; mọi output lấy từ lần chạy thật trên máy mình |
| Part 6 | Nhờ Claude Code đọc yêu cầu và script chấm (không sửa), đưa code từng file trong `app/` để tự copy-paste; nhờ viết Dockerfile, compose, `.dockerignore`, `.env.example`, `railway.toml`, `render.yaml` và test pytest | Code 6 file `app/*.py` kèm giải thích, file hạ tầng, 28 test | Tự paste và tự sửa lỗi (vd typo `HTTPExeption` làm app không import được, phát hiện nhờ test); chạy pytest và `check_production_ready.py` bản đầy đủ tới `PASS 12/12`; kiểm tra container chạy bằng user non-root, uvicorn là PID 1, `docker stop` tắt trong 1.2s |
| Part 3 | Nhờ Claude Code chạy Railway CLI (tạo project, Redis, biến môi trường, `railway up`, domain), viết `DEPLOYMENT.md`, so sánh `railway.toml`/`render.yaml`, tóm tắt pipeline Cloud Run; nhờ tra tài liệu Render Blueprint | Agent chạy trên Railway, bảng so sánh, mô tả pipeline | Tự chạy lại 4 lệnh curl trong PowerShell (200/200/401/200) và chụp 3 ảnh; đối chiếu `cloudbuild.yaml`, `service.yaml` |
