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

## AI log

| Part | Hỏi AI gì | Nhận được gì | Tự sửa / tự kiểm tra thế nào |
|---|---|---|---|
| Part 1 | Dùng Claude Code đọc `develop/app.py`, `production/app.py`, `config.py`; tìm anti-pattern và soạn bảng so sánh | Danh sách 9 anti-pattern kèm số dòng, bảng so sánh, giải thích vì sao log JSON của bản production không hiện | Đối chiếu từng số dòng trong code; tự chạy cả 2 bản và gọi curl, các output ở trên lấy từ lần chạy thật |
| Part 2 | Dùng Claude Code giải thích Dockerfile develop/production, multi-stage, compose + Nginx; build image, chạy stack và đo dung lượng | Câu trả lời Exercise 2.1, 2.3, sơ đồ stack, cách tính % giảm | Số MB lấy từ `docker images` / `docker image inspect` trên máy mình; tự đối chiếu số dòng trong Dockerfile, `docker-compose.yml`, `nginx.conf`; các output curl lấy từ lần chạy thật |
