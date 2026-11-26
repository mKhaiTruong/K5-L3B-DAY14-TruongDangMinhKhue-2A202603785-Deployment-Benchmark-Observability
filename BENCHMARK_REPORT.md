# Benchmark & Observability Report — Day 14

> Mọi con số lấy từ report JSON / CSV / screenshot thật trong `reports/`, `benchmark-results/`, `screenshots/`, không ước lượng.

**Họ tên:** Truong Dang Minh Khue
**Ngày chạy:** 2026-11-26
**Môi trường:** Windows 11 + WSL2 (Ubuntu, Python 3.12.3), Docker Desktop 28.4.0 (8 CPU / ~23.5 GB RAM cấp cho Docker)

---

## 1. SLO của agent

| SLI | SLO | Lý do chọn ngưỡng này |
|---|---|---|
| p95 latency `/ask` | < 500 ms | Ở tải bình thường (c ≤ 50) p95 đo được khoảng 220–273 ms (mục 2.1), nên 500 ms để dư gần gấp đôi cho dao động mà vẫn đủ nhanh cho một câu trả lời chat. Ngưỡng này vẫn bắt được 2 tình huống xấu đã đo: quá tải ở c=100 (p95 3443 ms) và 10% request chậm (p95 1690 ms, mục 2.2). Đặt theo p95 chứ không theo average vì average che tail latency. |
| Error rate `/ask` | < 2 % | Mock LLM có sẵn khoảng 1% lỗi upstream (`MOCK_ERROR_RATE=0.01`), và đo thực tế ra 0.33–1.33%. Ngưỡng 2% chừa error budget khoảng 1% cho dao động ngẫu nhiên. Vượt 2% (như 2.67% ở c=100) là dấu hiệu có vấn đề thật, không còn là nhiễu. |
| Accuracy trên golden dataset | ≥ 85 % | Bằng ngưỡng của job CI (`--min-accuracy 0.85`). Golden dataset có 23 câu, nên 85% nghĩa là được sai tối đa 3 câu. v2 ban đầu đạt 91.3%, sau khi sửa KB đạt 100%; v1 chỉ đạt 4.3% nên bị chặn. Ngoài ngưỡng accuracy còn kèm điều kiện **không regression** so với baseline, để một câu đang đúng không âm thầm bị sai đi. |

---

## 2. Benchmark hiệu năng (develop, `load_test.py`)

### 2.1 Concurrency vs latency (agent v2)

| Concurrency | RPS | p50 (ms) | p95 (ms) | p99 (ms) | Error rate | SLO |
|---|---|---|---|---|---|---|
| 1 | 4.35 | 190.6 | 220.0 | 1710.5 | 1.00% | ✅ PASS |
| 10 | 37.24 | 187.6 | 220.9 | 1704.1 | 0.33% | ✅ PASS |
| 50 | 105.22 | 194.4 | 272.5 | 1706.8 | 0.33% | ✅ PASS |
| 100 | 60.37 | 375.8 | 3443.5 | 3857.0 | 2.67% | ❌ FAIL (p95 > 500ms, error > 2%) |

Nguồn: `reports/load_v2_c1.json`, `load_v2_c10.json`, `load_v2_c50.json`, `load_v2_c100.json` (300 request mỗi mức, agent v2 ở `localhost:8002`, SLO mặc định p95 ≤ 500ms, error ≤ 2%).

**Nhận xét:** RPS **không** tăng tuyến tính. Theo Little's law, RPS ≈ concurrency / latency; với latency ~0.23s thì lý tưởng là ~4.3 / 43 / 217 / 435 req/s. Thực tế c=1 khớp (4.35), c=10 gần khớp (37.2, ~86%), c=50 chỉ còn ~48% (105.2) và c=100 còn **giảm** xuống 60.4 req/s. Lý do: agent chạy **1 process uvicorn** (một event loop, một lõi CPU) phải tự làm parse JSON, ghi log, cập nhật metrics cho mọi request, còn `load_test.py` chạy cùng máy và tranh CPU. Tới c=50 hệ thống bắt đầu bão hoà; ở c=100 request phải **xếp hàng** chờ event loop nên p50 tăng gấp đôi (375.8ms) và p95 vọt lên 3443.5ms. Tức là tăng concurrency quá điểm bão hoà không làm tăng throughput mà chỉ làm latency tăng. Muốn tăng tiếp phải scale ngang (nhiều worker / instance, xem mục 5). Error rate c=100 (2.67%, 8 lỗi 503 do mock LLM) cao hơn mức `MOCK_ERROR_RATE=0.01` mặc định; mock không có cơ chế quá tải nên phần chênh nhiều khả năng là do ngẫu nhiên trên 300 mẫu. p99 ~1.7s ở mọi mức là do `MOCK_SLOW_RATE=0.03` (3% request bị cộng thêm 1500ms), xem mục 2.2.

### 2.2 Tail latency

| `MOCK_SLOW_RATE` | avg (ms) | p95 (ms) | p99 (ms) |
|---|---|---|---|
| 0 | 191.8 | 219.6 | 225.2 |
| 0.03 (mặc định) | 252.0 | 222.3 | 1704.6 |
| 0.1 | 345.0 | 1690.3 | 1711.3 |

(300 requests, concurrency 20. RPS lần lượt là 100.8 → 66.4 → 47.8 req/s. Error rate 0.67–1.33%, đều do lỗi 503 giả lập, PASS SLO ≤ 2%.)

**Nhận xét:** Chỉ số nhạy nhất với request chậm là **tail percentile (p99, rồi tới p95)**. Mỗi request chậm mất khoảng 1.7 s.
- Ở rate 0.03 (khoảng 9/300 request chậm), p99 tăng vọt từ 225 lên 1705 ms, trong khi p95 gần như không đổi (222 ms), vì phần chậm chỉ chiếm 3% < 5%.
- Ở rate 0.1, phần chậm chiếm 10% > 5% nên p95 cũng nhảy lên 1690 ms và vi phạm SLO p95 ≤ 500 ms.
- Average chỉ tăng từ 192 lên 345 ms, trông vẫn "ổn", nên che mất việc 10% user phải chờ khoảng 1.7 s.

SLO không nên đặt theo average vì average bị số đông request nhanh kéo xuống, nên không phản ánh trải nghiệm của nhóm user bị chậm. Percentile trả lời đúng câu hỏi "X% user được phục vụ nhanh hơn ngưỡng". Ngoài ra RPS cũng giảm (100 → 48), vì request chậm giữ worker/connection lâu hơn.

---

## 3. Benchmark chất lượng (develop, `eval/run_eval.py`)

| Chỉ số | Agent v1 | Agent v2 | Agent v2 (sau khi sửa KB) |
|---|---|---|---|
| Accuracy | 4.3% (1/23) | 91.3% (21/23) | 100.0% (23/23) |
| Avg tokens / câu | 58.2 | 109.3 | 116.3 |
| Tổng cost (USD) | 0.000419 | 0.000764 | 0.000813 |
| Cost / câu đúng (USD) | 0.00041895 | 0.00003639 | 0.00003534 |
| Latency p50 / p95 (ms) | 170.5 / 1507.6 | 189.5 / 218.2 | 189.8 / 223.7 |
| Quality gate | ❌ FAIL (gate 80%) | ✅ PASS (gate 80%, baseline v1, 0 regression) | ✅ PASS (gate 100%, baseline v2, 0 regression) |

Nguồn: `reports/eval_v1.json`, `reports/eval_v2.json`, `reports/eval_v2_fixed.json`.

**Những câu v2 trả lời sai ban đầu và cách bạn sửa:**

| ID | Keyword bị thiếu | Bạn đã sửa gì |
|---|---|---|
| `security-02` (JWT khác gì API key) | `token`, `hết hạn`, `chữ ký` | Câu hỏi không chứa keyword nào trong `KNOWLEDGE_BASE` nên retrieval rỗng và agent trả lời chung chung. Thêm entry với trigger `["jwt", "api key", "xác thực"]`, nội dung nêu JWT là token có chữ ký số và có thời điểm hết hạn, còn API key là chuỗi tĩnh. |
| `scaling-03` (Kubernetes HPA scale theo chỉ số nào) | `cpu`, `memory`, `custom metrics` | Tương tự, KB không có "hpa" hay "kubernetes". Thêm entry với trigger `["hpa", "kubernetes", "autoscal"]`, nội dung nêu HPA scale theo CPU, memory hoặc custom metrics. |

Sửa ở `develop/utils/mock_llm.py` và chép sang `production/utils/mock_llm.py`. Có thêm `develop/tests/test_knowledge_base.py` để kiểm tra mọi câu trong golden dataset đều có câu trả lời chứa đủ keyword mong đợi, nhờ đó sửa KB về sau mà làm hỏng câu khác thì test bắt được.

**Nhận xét về trade-off chất lượng / chi phí / latency giữa v1 và v2:**

- **Chất lượng:** v2 có bước retrieval (mô phỏng RAG) nên tăng từ 4.3% lên 91.3%, rồi lên 100% sau khi bổ sung KB. Thiếu tài liệu trong KB là nguyên nhân chính khiến trả lời sai, chứ không phải do model.
- **Chi phí:** v2 tốn gần gấp đôi token mỗi câu (58 lên 109–116 token) vì câu trả lời dài và đầy đủ hơn, nên tổng cost tăng khoảng 1.8–1.9 lần. Nhưng **cost trên mỗi câu đúng giảm khoảng 12 lần** (0.00042 xuống 0.000035 USD). v1 rẻ nhưng gần như toàn trả lời sai, nên thực ra là đắt. Chỉ số cần theo dõi là cost / câu đúng, không phải tổng cost.
- **Latency:** p50 của v2 cao hơn khoảng 19 ms, chủ yếu do bước gọi KB (`MOCK_RETRIEVAL_MS` ≈ 20 ms). Chênh lệch p95 (1507.6 ở v1 so với 218.2 ở v2) là do ngẫu nhiên: lần chạy v1 dính 2 request chậm của `MOCK_SLOW_RATE`. Với 23 câu, p95 rất nhạy với 1–2 request chậm, nên không kết luận được v1 chậm hơn v2.
- Bản sửa KB chỉ thêm khoảng 7 token mỗi câu và 5.5 ms p95, đổi lại accuracy +8.7 điểm %, nên rất đáng làm.

**Job CI chặn merge (Exercise 7.3):** file `.github/workflows/eval.yml`, chạy mỗi khi có PR hoặc push lên `main`.

- Các bước: cài dependencies, chạy pytest, bật agent v2 (`MOCK_ERROR_RATE=0` để không fail ngẫu nhiên vì 503), chờ `/health` trả lời, rồi chạy `run_eval.py --min-accuracy 0.85 --baseline reports/eval_v2_fixed.json`.
- `run_eval.py` kết thúc bằng `raise SystemExit(0 if gate_ok else 1)`. GitHub Actions coi exit code khác 0 là step fail, nên job fail và PR hiện check ❌. Khi bật branch protection "Require status checks to pass" cho `main`, nút Merge sẽ bị khoá.
- Đã kiểm chứng ở local:
  - eval v2 (sau sửa) với đúng lệnh của CI: `✅ PASS`, **exit 0**
  - eval v1 với `--baseline reports/eval_v2.json` (giả lập một PR làm chất lượng tụt): accuracy 4.3%, **20 câu bị regression**, `❌ FAIL`, **exit 1**, nên PR đó sẽ bị chặn.

---

## 4. Observability stack (production)

### 4.1 Screenshot

- [x] Dashboard Grafana khi đang có tải (thấy rõ Golden Signals): `screenshots/grafana-dashboard.png`. Chụp lúc tải nền 15 user, `MOCK_ERROR_RATE=0.2` + `mock-llm-large`: Traffic 8.7 req/s, Error rate 20.76%, p95 694 ms, 2 instance, cost $5.37
- [x] Một trace chậm trong Jaeger (thấy span nào chiếm thời gian): `screenshots/jaeger-slow-trace.png`, trace `442ffa0…` 1.7 s, span `chat mock-llm-small` chiếm gần hết (chi tiết ở mục 4.3)
- [x] Một trace lỗi trong Jaeger (có event `exception`): `screenshots/jaeger-error-trace.png`, trace `537f1e9…`, event `exception`: `Upstream LLM error: 503 Service Unavailable (mock)`
- [x] Trang Alerts của Prometheus với ít nhất 1 alert đang **firing**: `screenshots/prometheus-alert-firing.png`, **2 alert cùng firing**: `AgentHighErrorRate` và `LLMCostBurnRateHigh`

### 4.2 Thí nghiệm "phá hệ thống"

| # | Thay đổi | Alert nào firing | Thời gian từ lúc đổi → firing | Panel nào phản ánh rõ nhất |
|---|---|---|---|---|
| A | `MOCK_ERROR_RATE=0.2` | `AgentHighErrorRate` | **88 s** (pending ở giây 35, `for: 1m`). Lần lặp lại khi dựng ảnh: 98 s | **Error rate** (Golden Signals) chuyển đỏ, khoảng 20%. "Requests/s theo status code" thấy rõ 503 tăng |
| B | `MOCK_SLOW_RATE=0.3` | `AgentHighLatencyP95` | **145 s** (pending ở giây 29, `for: 2m`) | **Latency /ask — p50 / p95 / p99**: p95 1.92 s, p99 1.98 s, trong khi p50 vẫn 0.21 s và avg chỉ 0.63 s |
| C | `LLM_MODEL=mock-llm-large` | `LLMCostBurnRateHigh` | **161 s** (pending ở giây 39, `for: 2m`, cửa sổ `[5m]`) | **Cost burn rate (USD/giờ)**: cửa sổ 1m tăng từ khoảng $1.05 lên $18.76/giờ (≈18 lần). "LLM latency p95 theo model": large ≈ 0.50 s so với small ≈ 0.20 s |
| D | `docker pause` 1 instance | `AgentInstanceDown` | **42 s** (pending ở giây 10, `for: 30s`) | **Instances up** giảm từ 2 xuống 1. Error rate của agent **không** phản ánh: Nginx trả 17 lỗi 504 trong 2 phút, nhưng agent không đếm được vì request chưa bao giờ tới nó |
| E | `AGENT_VERSION=v1` | Không có (theo dõi hơn 80 s) | — | **Retrieval hit ratio** mất dữ liệu (v1 không retrieval). **Tokens/s** giảm từ 954 xuống 566. **Phiên bản đang chạy** đổi sang v1. p95 còn *giảm* (0.20 s) và error 1.1%, nên mọi panel hạ tầng đều "xanh" |

Điều kiện chạy: tải nền Locust **15 user** (khoảng 7–10 req/s ở `/ask`), 2 instance agent. Mình dùng 15 thay vì 30 user như README gợi ý, vì ở 30 user cost nền đã khoảng $2.5/giờ, vượt ngưỡng `LLMCostBurnRateHigh` ($2/giờ). Trong lúc benchmark 100 user, alert này đã firing sẵn (khoảng $6.4/giờ). Với 15 user, cost nền khoảng $1/giờ, dưới ngưỡng, nên thí nghiệm C mới đo được. Thời gian đo bằng script poll `GET /api/v1/alerts` mỗi 5 giây, tính từ lúc chạy `docker compose up -d` với `.env` mới. Mỗi lần đổi `.env` thì container agent được tạo lại, mất khoảng 5–10 giây trước khi metric mới bắt đầu xuất hiện, nên số đo đã gồm cả thời gian đó.

Nhận xét: thời gian tới lúc firing ≈ thời gian để cửa sổ `rate()` "đầy" dữ liệu xấu + thời gian `for` + chu kỳ scrape/evaluate. Vì vậy `AgentInstanceDown` (không có cửa sổ rate, `for: 30s`) nhanh nhất, còn `LLMCostBurnRateHigh` (cửa sổ 5m, `for: 2m`) chậm nhất.

**Thí nghiệm E không làm alert nào firing. Bạn sẽ phát hiện loại sự cố này trong production bằng cách nào?**

Đây là lỗi **chất lượng**, không phải lỗi hạ tầng: request vẫn trả 200 và còn nhanh hơn, chỉ có nội dung là sai. Cách bắt:

1. **Chặn từ trước khi deploy:** quality gate trong CI (`.github/workflows/eval.yml`). Mục 3 đã chứng minh v1 đạt 4.3% và có 20 câu regression, nên `run_eval.py` trả exit 1 và PR bị chặn.
2. **Eval định kỳ trên production (synthetic / canary eval):** cron chạy `run_eval.py` vào URL thật mỗi 5–15 phút, đẩy kết quả accuracy thành metric (vd `agent_eval_accuracy`) rồi đặt alert `< 0.85`.
3. **Alert trên metric đại diện cho chất lượng:** retrieval hit ratio giảm hoặc mất dữ liệu (`absent()` hoặc `< 0.5`), tokens/câu hay độ dài câu trả lời tụt đột ngột, và tỉ lệ request theo `agent_version` khác với version mong đợi.
4. **Tín hiệu từ người dùng:** thumbs-down / feedback, tỉ lệ user hỏi lại.

### 4.3 Debug bằng trace

Chọn 1 trace chậm nhất bạn tìm được (lúc thí nghiệm B, `MOCK_SLOW_RATE=0.3`, tìm bằng Jaeger API v3 với `duration_min=1500ms`):

- `trace_id`: `442ffa001b334b024a497e604f8c2033`
- Tổng thời gian: **1742 ms** (span gốc `POST /ask`)
- Span chiếm nhiều thời gian nhất: **`chat mock-llm-small`** (1693 ms, **97.2%**). Các span còn lại: `agent.run` 1711 ms (span cha bọc LLM + retrieval), `agent.retrieve_context` 18 ms (1%). Kết luận: chậm do gọi LLM (request rơi vào nhánh `MOCK_SLOW_RATE`, cộng thêm khoảng 1.5 s), không phải do retrieval hay app.
- Dòng log tương ứng (grep theo `trace_id`, `docker compose -p k5-day14-observability logs agent | grep 442ffa00...`):

```json
{"ts": "2026-11-26T14:53:45.142536+00:00", "level": "INFO", "service": "observable-agent", "instance": "c8ebd8815245", "event": "llm_call", "trace_id": "442ffa001b334b024a497e604f8c2033", "span_id": "76f87ffcd9c60465", "request_id": "69c7234ec92b", "model": "mock-llm-small", "agent_version": "v2", "input_tokens": 72, "output_tokens": 40, "cost_usd": 3.5e-05, "llm_ms": 1692.6}
{"ts": "2026-11-26T14:53:45.142949+00:00", "level": "INFO", "service": "observable-agent", "instance": "c8ebd8815245", "event": "http_request", "trace_id": "442ffa001b334b024a497e604f8c2033", "span_id": "76f87ffcd9c60465", "request_id": "69c7234ec92b", "method": "POST", "route": "/ask", "status": 200, "ms": 1742.0}
```

`llm_ms` = 1692.6 trong log khớp với span `chat mock-llm-small` (1693 ms) trong trace, và `ms` = 1742.0 khớp với span `POST /ask`.

Trace lỗi (thí nghiệm A), có event `exception` ở span `chat mock-llm-small` và `agent.run`: `trace_id` `537f1e93b2074dafde3565b23b37c566`, log:

```json
{"ts": "2026-11-26T14:51:45.623233+00:00", "level": "INFO", "service": "observable-agent", "instance": "87a33b41eab1", "event": "llm_error", "trace_id": "537f1e93b2074dafde3565b23b37c566", "span_id": "b85d25ad0c75560e", "request_id": "54bc431805f1", "error": "Upstream LLM error: 503 Service Unavailable (mock)"}
```

---

## 5. Benchmark scaling (production, Locust headless, 100 users, 2 phút)

| Số instance | RPS | p50 (ms) | p95 (ms) | p99 (ms) | Failures |
|---|---|---|---|---|---|
| 1 | 69.38 | 190 | 240 | 1700 | 70 / 7794 (0.90%) |
| 3 | 69.64 | 190 | 220 | 1700 | 69 / 7882 (0.88%) |

Nguồn: dòng `Aggregated` trong `benchmark-results/scale_1_stats.csv` và `scale_3_stats.csv` (`/ask` + `/health`). Riêng `/ask`: 63.16 so với 63.21 req/s, p95 250 so với 220 ms. Tất cả failures đều là lỗi 503 do `MOCK_ERROR_RATE=0.01`, không có 502/504.

**Giải thích kết quả:** Scale lên 3 instance **gần như không cải thiện**: RPS giữ nguyên (69.4 so với 69.6), p95 chỉ giảm nhẹ 240 xuống 220 ms, còn p50 và p99 không đổi.

- **Nút thắt thứ nhất là bộ tạo tải (closed-loop), không phải agent.** Locust có `wait_time = between(0.5, 2)`, nên mỗi user gửi tối đa khoảng 1 / (1.25 s + 0.22 s) ≈ 0.68 req/s. 100 user cho khoảng 68 req/s, khớp với số đo. Thêm instance không làm user gửi nhanh hơn. Với 1 instance (0.5 CPU), agent cũng chưa bão hoà: p95 250 ms vẫn gần p95 lúc không tải (≈ 220 ms, mục 2). Phần p95 giảm nhẹ là do mỗi instance ít phải xếp hàng hơn.
- **Nút thắt thứ hai là latency của LLM.** p50 khoảng 190 ms gần như toàn bộ là thời gian gọi mock LLM (`MOCK_LATENCY_MS=120` + retrieval + overhead), và p99 khoảng 1700 ms là các request chậm do `MOCK_SLOW_RATE=0.03` (xem trace ở mục 4.3: span LLM chiếm 97%). Scale ngang chỉ tăng **sức chứa** (throughput tối đa), không làm từng lần gọi LLM nhanh hơn, nên p50 và p99 không đổi.
- Muốn thấy scale có tác dụng thì phải đẩy tải vượt điểm bão hoà của 1 instance: tăng số user hoặc giảm `wait_time`. Muốn giảm tail latency thì phải xử lý ở tầng LLM: timeout + retry/hedging, cache câu trả lời, hoặc dùng model nhanh hơn.

Lưu ý khi chạy: lần đầu chạy `scale_1` bị nhiễu (607 lỗi 502), vì `docker compose run` tự khởi động lại các service phụ thuộc. Agent bị tạo lại và scale theo `replicas: 2`, trong khi Nginx còn giữ IP cũ khoảng 10 giây. Mình đã scale lại về đúng 1 instance, chạy lại với `run --no-deps`, và file CSV ở trên là lần chạy sạch đó.

---

## 6. Kết luận

- 3 điều bạn học được về benchmark & observability:
  1. **Average nói dối, phải nhìn percentile.** Với `MOCK_SLOW_RATE=0.1`, avg chỉ từ 192 lên 345 ms, nhưng p95 từ 220 lên 1690 ms (mục 2.2). Với 3% request chậm, p95 vẫn đẹp nhưng p99 lên 1.7 s. SLO phải đặt theo p95/p99, và cần đủ mẫu thì percentile mới ổn định (23 câu eval quá ít để so p95).
  2. **Benchmark phải biết mình đang đo cái gì.** Thêm instance không tăng RPS (69.4 so với 69.6) vì nút thắt là Locust closed-loop và latency LLM, không phải agent (mục 5). Và một lệnh `docker compose run` vô tình tạo lại agent đã làm hỏng cả lần đo, ra 607 lỗi 502. Số liệu chỉ có giá trị khi đã loại được nhiễu từ chính công cụ đo.
  3. **Metric hạ tầng không thấy lỗi chất lượng, và metric của một service không thấy lỗi ở tầng trước nó.** Chuyển sang v1 thì mọi panel đều xanh, dù accuracy chỉ 4.3% (thí nghiệm E). Pause instance thì Nginx trả 504, nhưng error rate của agent không đổi (thí nghiệm D). Cần cả eval/quality gate lẫn giám sát ở tầng load balancer. Ngoài ra, trace + log JSON có chung `trace_id` giúp chỉ ra trong vài giây request chậm vì LLM (97% thời gian), không phải vì retrieval.
- Nếu đưa agent này lên production thật, bạn sẽ thêm metric / alert nào nữa?
  - **Giám sát từ ngoài vào:** synthetic check gọi `/ask` qua URL public mỗi phút, cùng metric 5xx/504 và latency ở tầng Nginx/LB (vd `nginx-prometheus-exporter`). Alert khi tỉ lệ 504 ở LB > 1% để bắt được trường hợp như thí nghiệm D.
  - **Chất lượng:** chạy eval định kỳ trên production, xuất metric `agent_eval_accuracy` và alert khi `< 0.85`. Alert khi `agent_retrieval_total{result="hit"}` tỉ lệ `< 0.5` hoặc `absent()`. Alert khi `agent_version` đang chạy khác version mong đợi.
  - **SLO burn-rate alert nhiều cửa sổ** (vd 5m và 1h, kiểu Google SRE) thay cho ngưỡng tĩnh, để vừa bắt nhanh sự cố lớn vừa không báo động vì spike ngắn.
  - **Cost:** cost / câu đúng và cost theo model; alert ngân sách theo ngày, không chỉ theo giờ. Theo dõi tỉ lệ request dùng model large.
  - **Saturation:** in-flight requests / event-loop lag, CPU/memory của container và độ dài hàng đợi, kèm alert để biết lúc nào cần scale (nên kết hợp autoscaling theo RPS hoặc in-flight).
  - **LLM upstream:** tỉ lệ lỗi và timeout của từng provider/model, số lần retry, và p99 của `llm_request_duration_seconds` theo model.
