# Deployment Information

## Public URL
https://k5-l3b-day14-nguyennangthinh-2a202604028.onrender.com

## Platform
Render

## Test Commands

### Health Check
```bash
curl https://k5-l3b-day14-nguyennangthinh-2a202604028.onrender.com/health
# Expected: {"status": "ok"}
```

### Readiness Check
```bash
curl https://k5-l3b-day14-nguyennangthinh-2a202604028.onrender.com/ready
# Expected: {"ready": true}
```

### API Test (with authentication)
```bash
curl -X POST https://k5-l3b-day14-nguyennangthinh-2a202604028.onrender.com/ask \
  -H "X-API-Key: YOUR_KEY" \
  -H "Content-Type: application/json" \
  -d '{"user_id": "test", "question": "Hello"}'
```

## Environment Variables Set
- PORT (injected by Render)
- REDIS_URL
- AGENT_API_KEY
- ENVIRONMENT
- RATE_LIMIT_PER_MINUTE
- DAILY_BUDGET_USD
- MONTHLY_BUDGET_USD

## Screenshots
- [Deployment dashboard](screenshots/dashboard.png)
- [Service running](screenshots/running.png)
- [Test results](screenshots/test.png)
