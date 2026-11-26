# Benchmark & Observability Report — Day 14

> Copy file này thành `BENCHMARK_REPORT.md` trong repo của bạn và điền đầy đủ.
> Mọi con số phải lấy từ report JSON / CSV / screenshot thật, không ước lượng.

**Họ tên:** Nguyễn Năng Thịnh (2A202604028)
**Ngày chạy:** 2026-11-26
**Môi trường:** macOS (Apple Silicon), Docker Desktop

---

## 1. SLO của agent

| SLI | SLO | Lý do chọn ngưỡng này |
|---|---|---|
| p95 latency `/ask` | ≤ 500 ms | Đảm bảo 95% người dùng nhận phản hồi dưới 0.5 giây, giữ trải nghiệm hội thoại mượt mà |
| Error rate `/ask` | ≤ 2.0 % | Cho phép một tỉ lệ lỗi nhỏ từ upstream LLM (1% mặc định) nhưng vẫn đảm bảo độ tin cậy dịch vụ |
| Accuracy trên golden dataset | ≥ 80 % (và 100 % sau khi bổ sung KB) | Ngăn regression chất lượng câu trả lời trước khi deploy |

---

## 2. Benchmark hiệu năng (develop, `load_test.py`)

### 2.1 Concurrency vs latency (agent v2)

| Concurrency | RPS | p50 (ms) | p95 (ms) | p99 (ms) | Error rate | SLO |
|---|---|---|---|---|---|---|
| 1 | 4.75 | 192.5 | 218.9 | 1665.3 | 1.00% | PASS |
| 10 | 37.04 | 194.8 | 317.8 | 1693.4 | 0.67% | PASS |
| 50 | 134.83 | 190.6 | 224.8 | 237.2 | 1.67% | PASS |
| 100 | 56.09 | 347.6 | 3574.9 | 3825.3 | 1.33% | FAIL |

**Nhận xét:** RPS có tăng tuyến tính theo concurrency không? Vì sao?

Không tăng tuyến tính ở mức cao: từ `c=1` (4.75 req/s) lên `c=10` (37.04 req/s) và `c=50` (134.83 req/s) RPS tăng gần tuyến tính nhờ async I/O, nhưng tới `c=100` thì RPS tụt xuống 56.09 req/s và `p95` vọt lên 3574.9 ms (vi phạm SLO ≤ 500 ms) do nghẽn event loop / socket / CPU trên một process đơn lẻ khi xử lý 100 kết nối đồng thời.

### 2.2 Tail latency

| `MOCK_SLOW_RATE` | avg (ms) | p95 (ms) | p99 (ms) |
|---|---|---|---|
| 0 | 189.2 | 218.2 | 225.8 |
| 0.03 (mặc định) | 230.4 | 218.8 | 1686.7 |
| 0.1 | 330.0 | 1686.9 | 1712.0 |

**Nhận xét:** Chỉ số nào nhạy nhất với request chậm? Vì sao SLO không nên đặt theo average?

`p99` (và `p95` khi tỉ lệ chậm đạt 10%) nhạy nhất với request chậm (`p99` nhảy từ 225.8 ms lên 1686.7 ms ngay khi `MOCK_SLOW_RATE=0.03`). Nếu đặt SLO theo `average` (chỉ tăng nhẹ từ 189.2 ms lên 230.4 ms ở 3%), hệ thống sẽ che giấu tail latency và bỏ sót việc 3–10% người dùng đang phải chờ hơn 1.6 giây.

---

## 3. Benchmark chất lượng (develop, `eval/run_eval.py`)

| Chỉ số | Agent v1 | Agent v2 | Agent v2 (sau khi sửa KB) |
|---|---|---|---|
| Accuracy | 4.3% (1/23) | 91.3% (21/23) | 100.0% (23/23) |
| Avg tokens / câu | 57.6 | 109.3 | 113.0 |
| Tổng cost (USD) | $0.000411 | $0.000764 | $0.000785 |
| Cost / câu đúng (USD) | $0.00041115 | $0.00003639 | $0.00003413 |
| Quality gate | FAIL | PASS | PASS |

**Những câu v2 trả lời sai ban đầu và cách bạn sửa:**

| ID | Keyword bị thiếu | Bạn đã sửa gì |
|---|---|---|
| `security-02` | `token`, `hết hạn`, `chữ ký` | Thêm entry về JWT vs API key vào `KNOWLEDGE_BASE` trong `utils/mock_llm.py` |
| `scaling-03` | `cpu`, `memory`, `custom metrics` | Thêm entry về Kubernetes HPA vào `KNOWLEDGE_BASE` trong `utils/mock_llm.py` |

**Nhận xét về trade-off chất lượng / chi phí / latency giữa v1 và v2:**

Agent `v2` (có RAG retrieval) tốn thêm ~20 ms retrieval và gần gấp đôi token/câu (`109.3`–`113.0` so với `57.6`), làm tổng cost tăng từ `$0.000411` lên `$0.000785`. Tuy nhiên, vì accuracy tăng vọt từ `4.3%` lên `100%`, chỉ số **cost / câu đúng** của `v2` (`$0.00003413`) thực tế rẻ hơn **~12 lần** so với `v1` (`$0.00041115`).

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
