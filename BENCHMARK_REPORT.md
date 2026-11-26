# Benchmark & Observability Report — Day 14

> Mọi con số lấy từ report JSON / CSV / screenshot thật trong `reports/`, `benchmark-results/`, `screenshots/`, không ước lượng.

**Họ tên:** Truong Dang Minh Khue
**Ngày chạy:** 2026-11-26
**Môi trường:** Windows 11 + WSL2 (Ubuntu, Python 3.12.3), Docker Desktop 28.4.0 (8 CPU / ~23.5 GB RAM cấp cho Docker)

---

## 1. SLO của agent

| SLI | SLO | Lý do chọn ngưỡng này |
|---|---|---|
| p95 latency `/ask` | < ___ ms | |
| Error rate `/ask` | < ___ % | |
| Accuracy trên golden dataset | ≥ ___ % | |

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
| 0 | | | |
| 0.03 (mặc định) | | | |
| 0.1 | | | |

**Nhận xét:** Chỉ số nào nhạy nhất với request chậm? Vì sao SLO không nên đặt theo average?

...

---

## 3. Benchmark chất lượng (develop, `eval/run_eval.py`)

| Chỉ số | Agent v1 | Agent v2 | Agent v2 (sau khi sửa KB) |
|---|---|---|---|
| Accuracy | | | |
| Avg tokens / câu | | | |
| Tổng cost (USD) | | | |
| Cost / câu đúng (USD) | | | |
| Quality gate | PASS / FAIL | PASS / FAIL | PASS / FAIL |

**Những câu v2 trả lời sai ban đầu và cách bạn sửa:**

| ID | Keyword bị thiếu | Bạn đã sửa gì |
|---|---|---|
| | | |

**Nhận xét về trade-off chất lượng / chi phí / latency giữa v1 và v2:**

...

---

## 4. Observability stack (production)

### 4.1 Screenshot

- [ ] Dashboard Grafana khi đang có tải (thấy rõ Golden Signals)
- [ ] Một trace chậm trong Jaeger (thấy span nào chiếm thời gian)
- [ ] Một trace lỗi trong Jaeger (có event `exception`)
- [ ] Trang Alerts của Prometheus với ít nhất 1 alert đang **firing**

### 4.2 Thí nghiệm "phá hệ thống"

| # | Thay đổi | Alert nào firing | Thời gian từ lúc đổi → firing | Panel nào phản ánh rõ nhất |
|---|---|---|---|---|
| A | `MOCK_ERROR_RATE=0.2` | | | |
| B | `MOCK_SLOW_RATE=0.3` | | | |
| C | `LLM_MODEL=mock-llm-large` | | | |
| D | `docker pause` 1 instance | | | |
| E | `AGENT_VERSION=v1` | | | |

**Thí nghiệm E không làm alert nào firing. Bạn sẽ phát hiện loại sự cố này trong production bằng cách nào?**

...

### 4.3 Debug bằng trace

Chọn 1 trace chậm nhất bạn tìm được:

- `trace_id`: ...
- Tổng thời gian: ... ms
- Span chiếm nhiều thời gian nhất: ... (... ms, ...%)
- Dòng log tương ứng (grep theo `trace_id`):

```json

```

---

## 5. Benchmark scaling (production, Locust headless, 100 users, 2 phút)

| Số instance | RPS | p50 (ms) | p95 (ms) | p99 (ms) | Failures |
|---|---|---|---|---|---|
| 1 | | | | | |
| 3 | | | | | |

**Giải thích kết quả:** Scale có cải thiện p95 không? Nút thắt nằm ở đâu?

...

---

## 6. Kết luận

- 3 điều bạn học được về benchmark & observability:
  1. ...
  2. ...
  3. ...
- Nếu đưa agent này lên production thật, bạn sẽ thêm metric / alert nào nữa?

...
