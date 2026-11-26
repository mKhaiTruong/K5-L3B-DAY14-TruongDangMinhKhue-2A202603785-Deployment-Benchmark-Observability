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
