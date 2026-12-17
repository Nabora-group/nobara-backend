# Rate Limiting

Public and abuse-prone API endpoints are rate limited with
[SlowAPI](https://slowapi.readthedocs.io/). Limits are applied per client IP.

When a limit is exceeded the API returns:

```http
HTTP/1.1 429 Too Many Requests
Retry-After: 42
X-RateLimit-Limit: 10
X-RateLimit-Remaining: 0
X-RateLimit-Reset: 1760000042
Content-Type: application/json
```

```json
{
  "detail": "Too many requests. Please try again later."
}
```

---

## Limits

| Endpoint | Limit |
|----------|-------|
| `POST /v1/auth/login` | 10/minute and 100/hour |
| `POST /v1/auth/refresh` | 60/minute |
| `POST /v1/auth/forgot-password` | 10/hour |
| `POST /v1/auth/reset-password` | 10/hour |
| `POST /v1/auth/otp/request` | 5/minute and 20/hour |
| `POST /v1/auth/otp/login` | 10/minute and 50/hour |
| `POST /v1/contact-messages` | 5/minute and 20/hour |
| `POST /v1/invitations/accept` | 10/hour |
| `GET /v1/posts` | 120/minute |
| `GET /v1/posts/{post_id}` | 120/minute |
| `POST /v1/uploads` | 20/minute |

`GET /health` is intentionally unlimited so the keep-alive cron is never
blocked. Authenticated CRUD, notifications, and the SSE stream are not limited
in this pass.

> SQLAdmin `/admin/login` is not covered by these route-level limits. Add a
> reverse-proxy rule or separate middleware if admin login brute-force
> protection is needed.

---

## Client IP

The limiter uses the first hop in `X-Forwarded-For` because the API runs behind
Render's proxy. If that header is absent, it falls back to the direct socket
address.

```dotenv
RATE_LIMIT_TRUST_X_FORWARDED_FOR=true
```

Set this to `false` only when the app is directly exposed to clients and no
trusted proxy sets the header.

---

## Configuration

```dotenv
RATE_LIMIT_ENABLED=true
RATE_LIMIT_STORAGE_URI=memory://
RATE_LIMIT_TRUST_X_FORWARDED_FOR=true
```

Limits are defined in `src/nabora_crm/core/rate_limit.py` as constants and
imported by the routers. Adjust them there and update this table.

### Storage

The current Render deployment runs a single application process, so the
default in-process memory storage is sufficient.

- Counters reset whenever the process restarts or redeploys.
- Multiple instances/workers each keep their own counters.
- To share limits across instances, point `RATE_LIMIT_STORAGE_URI` at Redis
  (for example `redis://...`) and install Redis support for `limits`.

---

## Testing

Rate limits are reset automatically before and after every test via an autouse
fixture in `tests/conftest.py`. Dedicated coverage lives in
`tests/test_rate_limit.py`:

- login returns `429` after the configured number of attempts;
- the 429 body and headers are correct;
- contact submissions are limited;
- `X-Forwarded-For` client-IP extraction is respected.

Run the suite with:

```bash
uv run pytest
```

---

## Implementation

- `src/nabora_crm/core/rate_limit.py` — limiter, client-IP key, 429 handler,
  limit constants.
- `src/nabora_crm/main.py` — registers the limiter and exception handler and
  exposes rate-limit headers through CORS.
- Module routers use the `@limiter.limit(...)` decorator.
