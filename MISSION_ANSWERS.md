# MISSION ANSWERS — DAY 14

## Part 1 — Localhost vs Production

### Exercise 1.1
Các anti-pattern phát hiện được trong `01-localhost-vs-production/develop/app.py`:
1. **Hardcoded secrets (dòng 17–18):** `OPENAI_API_KEY = "sk-hardcoded-fake-key-never-do-this"` và `DATABASE_URL = "postgresql://admin:password123@localhost:5432/mydb"` được ghi cứng trong source code, nếu push lên Git sẽ lộ secret ngay lập tức.
2. **Không có config management (dòng 21–22):** `DEBUG = True` và `MAX_TOKENS = 500` ghi cứng, không đọc từ biến môi trường nên không thể đổi theo môi trường dev/staging/production.
3. **Dùng `print()` và log lộ secret (dòng 33–34, 38):** Dùng `print()` thay vì structured JSON logging, lại còn in thẳng `OPENAI_API_KEY` ra stdout (`print(f"[DEBUG] Using key: {OPENAI_API_KEY}")`).
4. **Không có health check / readiness endpoint:** Không có `/health` hay `/ready` để platform (Docker, Railway, Render, Load Balancer) biết container còn sống hay sẵn sàng nhận traffic.
5. **Host, port và reload cố định (dòng 49–54):** `host="localhost"`, `port=8000`, `reload=True`. Trong container `localhost` không nhận kết nối từ bên ngoài, `port=8000` không nhận biến `PORT` do cloud platform inject, và `reload=True` không phù hợp production.
6. **Không xử lý graceful shutdown:** Không có `lifespan` hay `SIGTERM` handler, khiến request đang xử lý bị cắt ngang khi container tắt/restart.

### Exercise 1.2
Kết quả chạy và gọi bản `develop`:
```bash
curl -sS -X POST "http://127.0.0.1:8010/ask?question=Hello"
# {"answer":"Tôi là AI agent được deploy lên cloud. Câu hỏi của bạn đã được nhận."}
```
(Chạy được trên local nhưng chưa production-ready vì các anti-pattern ở Exercise 1.1.)

### Exercise 1.3
| Feature | Develop (`develop/app.py`) | Production (`production/app.py` + `config.py`) | Tại sao quan trọng? |
| --- | --- | --- | --- |
| Config | Hardcode (`OPENAI_API_KEY`, `PORT=8000`, `DEBUG=True`) | Đọc từ env vars qua `Settings` dataclass và `.validate()` | Tách biệt config khỏi code (12-Factor), không lộ secret trên Git, fail-fast nếu thiếu key ở production |
| Health check | Không có | Có `/health` (liveness) và `/ready` (readiness, trả 503 khi chưa sẵn sàng) | Platform tự động restart khi app chết và chỉ route traffic khi app đã khởi động xong |
| Logging | `print()` plain text, log cả API key | `logging` xuất JSON có cấu trúc, không log secret | Dễ parse/tìm kiếm trên hệ thống log tập trung (Loki, Datadog) và đảm bảo bảo mật |
| Shutdown | Tắt đột ngột | `lifespan` + `signal.signal(signal.SIGTERM, handle_sigterm)` | Cho phép các request đang xử lý hoàn thành trước khi container dừng, tránh lỗi 502/504 |
| Network binding | `host="localhost"`, `port=8000`, `reload=True` | `host="0.0.0.0"`, `port=PORT`, `reload=settings.debug` | Container nhận được traffic từ bên ngoài và tương thích với port động của cloud platform |

## Part 2 — Docker

### Exercise 2.1 — Dockerfile cơ bản (`02-docker/develop/Dockerfile`)
1. **Base image:** `python:3.11` (bản full Python distribution, dung lượng ~1 GB).
2. **Working directory:** `/app` (`WORKDIR /app`).
3. **Tại sao `COPY requirements.txt` trước `COPY . .`?** Để tận dụng **Docker layer cache**. `requirements.txt` ít thay đổi hơn source code; nếu copy và `pip install` trước, khi sửa code (`app.py`) Docker chỉ build lại từ bước `COPY app.py` trở đi mà không phải tải và cài lại toàn bộ thư viện.
4. **Khác nhau giữa `CMD` và `ENTRYPOINT`:**
   - `CMD` định nghĩa lệnh + tham số mặc định khi container chạy, **dễ bị ghi đè** khi truyền thêm command lúc `docker run <image> <other-cmd>`.
   - `ENTRYPOINT` cố định file thực thi chính của container; các tham số truyền từ `docker run` (hoặc `CMD`) sẽ được nối vào làm đối số cho `ENTRYPOINT`.

### Exercise 2.2 — Build và chạy container develop
- Build image `my-agent:develop` từ `02-docker/develop/Dockerfile` và chạy container port `8012:8000`:
```bash
curl -sS -X POST "http://127.0.0.1:8012/ask?question=What+is+Docker%3F"
# {"answer":"Container là cách đóng gói app để chạy ở mọi nơi. Build once, run anywhere!"}
```

### Exercise 2.3 — Multi-stage build và so sánh kích thước (`02-docker/production/Dockerfile`)
- **Stage 1 (`builder`, từ `python:3.11-slim`):** Cài `gcc`, `libpq-dev` và `pip install --user -r requirements.txt` vào `/root/.local`.
- **Stage 2 (`runtime`, từ `python:3.11-slim`):** Tạo non-root user `appuser`, chỉ `COPY --from=builder /root/.local` sang `/home/appuser/.local`, copy `main.py` + `utils/mock_llm.py`, cấu hình `HEALTHCHECK` và `USER appuser`.
- **Vì sao nhỏ hơn?** Không mang theo `gcc`, `libpq-dev`, apt cache và các file trung gian của bước build sang image cuối.
- **Kích thước đo bằng `docker images my-agent`:**
  - `my-agent:develop`: **1.17 GB** (1170 MB)
  - `my-agent:advanced`: **188 MB**
  - **Chênh lệch:** giảm **982 MB**, tương đương nhỏ hơn **~83.9%**.

### Exercise 2.4 — Docker Compose stack (`02-docker/production/docker-compose.yml`)
- **Sơ đồ kiến trúc:**
```text
Client ──▶ Nginx (:80 / :443, rate limit + reverse proxy)
             │
             ▼ (network: internal)
           Agent (:8000, FastAPI)
             ├──▶ Redis (:6379, session cache & rate limiting)
             └──▶ Qdrant (:6333, vector database cho RAG)
```
- **Các service giao tiếp:** Cùng nằm trong bridge network `internal`, gọi nhau qua service name (`agent:8000`, `redis:6379`, `qdrant:6333`). Chỉ `nginx` expose port `80/443` ra ngoài.
- **Kết quả test qua Nginx:**
  - `GET http://localhost/health` → `{"status":"ok","uptime_seconds":3.8,"version":"2.0.0",...}`
  - `POST http://localhost/ask` → `{"answer":"Đây là câu trả lời từ AI agent (mock). Trong production, đây sẽ là response từ OpenAI/Anthropic."}`

## Part 3 — Cloud Deployment

### Exercise 3.1 / 3.2 — Deploy Agent Part 6 (`06-lab-complete/`)
- **Public URL:** https://k5-l3b-day14-nguyennangthinh-2a202604028.onrender.com (xem chi tiết tại `DEPLOYMENT.md` và ảnh trong `screenshots/`).
- **So sánh `railway.toml` và `render.yaml`:**
  - `railway.toml`: dùng định dạng TOML ngắn gọn (`[build] builder = "DOCKERFILE"`, `[deploy] healthcheckPath = "/health"`), biến môi trường và secret (`AGENT_API_KEY`, `REDIS_URL`) cấu hình trực tiếp trên Railway Dashboard hoặc CLI (`railway variables set`), Railway tự inject `PORT`.
  - `render.yaml`: dùng Render Blueprint YAML khai báo đầy đủ service (`type: web`, `runtime: docker`, `healthCheckPath: /health`) cùng danh sách `envVars`; các secret bắt buộc dùng `sync: false` hoặc `generateValue: true` để không lộ giá trị thật trong Git.

### Exercise 3.3 — Google Cloud Run CI/CD Pipeline (`cloudbuild.yaml` & `service.yaml`)
- Pipeline trong `cloudbuild.yaml` gồm 4 bước tuần tự (`waitFor`):
  1. **test:** chạy `pytest tests/ -v --tb=short` trong `python:3.11-slim`.
  2. **build:** build Docker image gắn tag `$COMMIT_SHA` và `latest` (tận dụng `--cache-from`).
  3. **push:** đẩy image lên Google Container Registry (`gcr.io/$PROJECT_ID/ai-agent`).
  4. **deploy:** chạy `gcloud run deploy` lên region `asia-southeast1`, cấu hình autoscale (`min-instances=1`, `max-instances=10`), CPU/RAM (`1` vCPU, `512Mi`) và mount secret từ Secret Manager.
- File `service.yaml` (Knative Service IaC) định nghĩa thêm `containerConcurrency: 80`, `livenessProbe` (`/health`), `startupProbe` (`/ready`) và tham chiếu secret qua `secretKeyRef`.

## Part 4 — API Security

### Exercise 4.1 — API Key Authentication (`04-api-gateway/develop/`)
- **Không có API key (401):**
```http
HTTP/1.1 401 Unauthorized
content-type: application/json

{"detail":"Missing API key. Include header: X-API-Key: <your-key>"}
```
- **Có API key đúng (200):**
```http
HTTP/1.1 200 OK
content-type: application/json

{"question":"Hello","answer":"Agent đang hoạt động tốt! (mock response) Hỏi thêm câu hỏi đi nhé."}
```

### Exercise 4.2 — JWT Authentication (`04-api-gateway/production/`)
- Lấy token từ `POST /auth/token` với tài khoản `student / demo123` (độ dài token: 168 ký tự, đã che giá trị token).
- Gọi `POST /ask` với `Authorization: Bearer <TOKEN_DA_CHE>`:
```http
HTTP/1.1 200 OK
content-type: application/json
x-content-type-options: nosniff
x-frame-options: DENY
x-xss-protection: 1; mode=block
referrer-policy: strict-origin-when-cross-origin

{"question":"Explain JWT","answer":"Tôi là AI agent được deploy lên cloud. Câu hỏi của bạn đã được nhận.","usage":{"requests_remaining":9,"budget_remaining_usd":1.9e-05}}
```

### Exercise 4.3 — Rate Limiting (`rate_limiter.py`)
- **Thuật toán:** Sliding Window Counter (dùng `collections.deque` lưu timestamp các request trong cửa sổ `window_seconds = 60` giây; mỗi lần kiểm tra sẽ pop các timestamp cũ hơn `now - 60`).
- **Giới hạn:** `rate_limiter_user` cho phép tối đa `10` requests / 60 giây (`rate_limiter_admin` cho phép `100` requests / 60 giây).
- **Bypass / nâng giới hạn cho admin:** Trong `app.py` (`ask_agent`), dựa vào `user["role"]` giải mã từ JWT: nếu `role == "admin"` thì chọn `rate_limiter_admin` (100 req/phút) thay vì `rate_limiter_user` (10 req/phút).
- **Kết quả chạy vòng lặp gọi liên tục sau request đầu tiên:**
  - Request 1..9 → `HTTP 200` (tổng 10 request thành công trong cửa sổ 60s)
  - Request 10+ → `HTTP 429 Too Many Requests`:
```http
HTTP/1.1 429 Too Many Requests
x-ratelimit-limit: 10
x-ratelimit-remaining: 0
retry-after: 59
content-type: application/json

{"detail":{"error":"Rate limit exceeded","limit":10,"window_seconds":60,"retry_after_seconds":59}}
```

### Exercise 4.4 — Cost Guard (`cost_guard.py`)
- **Cách hoạt động:**
  - `check_budget(user_id)` chạy **trước** khi gọi LLM: kiểm tra tổng chi phí toàn hệ thống (`global_daily_budget_usd = $10.0`, vượt thì trả `503`) và chi phí trong ngày của user (`daily_budget_usd = $1.0`, vượt thì trả `402 Payment Required`). Nếu đạt ngưỡng `warn_at_pct = 80%` thì ghi log cảnh báo.
  - `record_usage(user_id, input_tokens, output_tokens)` chạy **sau** khi gọi LLM: tính chi phí theo đơn giá token (`PRICE_PER_1K_INPUT_TOKENS = 0.00015`, `PRICE_PER_1K_OUTPUT_TOKENS = 0.0006`) rồi cộng dồn vào bản ghi trong ngày của user và `_global_cost`.
  - Trong production (như Part 6), state chi phí được lưu trong **Redis** (vd `INCRBYFLOAT` với key theo ngày/tháng + `EXPIRE`) để chia sẻ giữa nhiều worker/instance và không bị mất khi restart.
- **Vì sao cần cả Rate Limit lẫn Cost Guard?** Rate limit bảo vệ **tốc độ** (chống spam/DDoS, tránh quá tải CPU/worker theo giây/phút), còn Cost Guard bảo vệ **tiền bạc** (một user gọi chậm đúng rate limit nhưng gửi prompt cực dài/nhiều token vẫn có thể làm đội chi phí LLM API).

## Part 5 — Scaling & Reliability

### Exercise 5.1 — Health checks (`/health` vs `/ready`)
- **Liveness (`GET /health`):** Kiểm tra process còn sống không. Phải luôn trả `200` khi app còn chạy (kể cả khi Redis chưa sẵn sàng) để tránh platform restart container liên tục một cách vô ích.
- **Readiness (`GET /ready`):** Kiểm tra app đã sẵn sàng nhận traffic chưa (đã load xong, không trong trạng thái shutdown, kết nối Redis/DB thành công). Trả `200` khi sẵn sàng và `503` khi chưa sẵn sàng để Load Balancer ngừng route request mới vào instance đó.

### Exercise 5.2 — Graceful shutdown
- Khi nhận `SIGTERM` từ orchestrator (`docker stop` / cloud platform), app chuyển trạng thái `_is_ready = False` để `/ready` trả `503` (ngừng nhận traffic mới từ Load Balancer), chờ các `_in_flight_requests` hoàn thành rồi mới đóng kết nối và thoát với exit code `0`.

### Exercise 5.3 — Stateless design
- **Vấn đề khi lưu state trong RAM:** Khi scale nhiều instance, Request 1 của user vào Instance 1 (lưu vào RAM của Instance 1), Request 2 vào Instance 2 sẽ không thấy session/rate-limit/cost của user đó.
- **Giải pháp:** Lưu toàn bộ state (conversation history, rate limit, cost guard) vào **Redis** dùng chung.

### Exercise 5.4 & 5.5 — Load balancing với 3 instances (`test_stateless.py`)
Chạy `docker compose -p k5-day14-scaling up -d --build --scale agent=3` và `python test_stateless.py`:
```text
Session ID: fd6682cd-69ba-4e52-a53d-3467c7d4244c
Request 1: [instance-e859b7]
Request 2: [instance-f51feb]
Request 3: [instance-198ca6]
Request 4: [instance-e859b7]
Request 5: [instance-f51feb]

Total requests: 5
Instances used: {'instance-198ca6', 'instance-f51feb', 'instance-e859b7'}
✅ All requests served despite different instances!
Total messages: 10
✅ Session history preserved across all instances via Redis!
```
**Giải thích:** Nginx phân phối round-robin 5 request tới cả 3 instance khác nhau (`instance-e859b7`, `instance-f51feb`, `instance-198ca6`), nhưng toàn bộ 10 messages (5 turns) của session vẫn được lưu trữ và truy xuất nguyên vẹn vì state nằm tập trung trong Redis.

## Part 6 — Final Project

Kết quả chạy `python check_production_ready.py` trong `06-lab-complete/` (bản đầy đủ, có Docker):

```text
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
```
(Kích thước Docker image: **184 MB**, `docker stop` tắt êm với exit code 0 trong **0.5s**.)

## AI log
- **Công cụ sử dụng:** Antigravity (Gemini 4 Hydrogen).
- **Nội dung đã hỏi / thực hiện:**
  - Hỗ trợ phân tích anti-patterns, chạy kiểm chứng thực tế từng checkpoint CP0–CP5 (build Docker, test API Security 401/200/429, scale 3 instances với Redis + Nginx).
  - Gợi ý cấu trúc hoàn thiện các phần `TODO` trong `06-lab-complete/` (`app/config.py`, `app/auth.py`, `app/redis_client.py`, `app/rate_limiter.py`, `app/cost_guard.py`, `app/main.py`, `Dockerfile`, `docker-compose.yml`, `.dockerignore`, `.env.example`, `railway.toml`, `render.yaml`).
- **Tự kiểm tra:** Đã trực tiếp chạy `python check_production_ready.py` (bản đầy đủ có Docker) trong `06-lab-complete/` và đạt `PASS 12/12` (43/43 checks). Mọi số đo kích thước image, HTTP status và kết quả `test_stateless.py` đều lấy từ output chạy thực tế trên máy.