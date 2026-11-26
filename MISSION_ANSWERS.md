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

## AI log

| Part | Hỏi AI gì | Nhận được gì | Tự sửa / tự kiểm tra thế nào |
|---|---|---|---|
| Part 1 | Dùng Claude Code đọc `develop/app.py`, `production/app.py`, `config.py`; tìm anti-pattern và soạn bảng so sánh | Danh sách 9 anti-pattern kèm số dòng, bảng so sánh, giải thích vì sao log JSON của bản production không hiện | Đối chiếu từng số dòng trong code; tự chạy cả 2 bản và gọi curl, các output ở trên lấy từ lần chạy thật |
