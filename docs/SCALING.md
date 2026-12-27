# Scaling proposal

This document is a proposal. It is not built or tested in this project.

## Goal

Serve about 10,000 concurrent users. The current app already uses managed
PostgreSQL (Supabase) and serverless hosting (Vercel), but it still has one
synchronous app tier, in-memory rate limiting, and email sent inside the
request.

## Load assumptions

- 10,000 concurrent sessions at peak.
- Load estimate (assumption): 10,000 users each sending one request every
  10 seconds is about 1,000 requests per second.
- Most requests are reads (dashboard, forms). Writes happen on register,
  login, verify, and password reset.
- Email sending is slow and must not block request handling.
- Users are spread across regions, but one region is acceptable for a first
  step.

## Current state and bottlenecks

What is built now:

- App: Flask on Vercel serverless functions (`api/index.py`), one function per
  request path in one region.
- Database: Supabase PostgreSQL 17 through the shared pooler. Vercel uses the
  transaction pooler (port 6543) with `NullPool`; local runs use the session
  pooler (port 5432).
- Cache and rate limits: Flask-Limiter with `memory://`, so counters live in
  each function instance.
- Email: Gmail SMTP sent inside the request.

Bottlenecks at 10,000 users:

- Synchronous SMTP inside the request. Gmail has daily send limits, and SMTP
  latency adds to every login and resend. Response time can reveal whether an
  account exists.
- Rate limits in `memory://` are per instance, so the real limit grows with
  the number of instances.
- Pooler connection limits. Each concurrent request holds a database
  connection; a burst can exhaust the Supabase pooler.
- Password hashing (scrypt) uses CPU and memory during login spikes.
- Single region. Vercel functions and the Supabase pooler both run in
  `eu-west-1`, so distant users see slow responses.
- No queue, no shared cache, no metrics or tracing.

## Proposed scaled design

```mermaid
flowchart LR
    User[Users] --> CDN[CDN / static assets]
    User --> LB[Global load balancer / edge]
    LB --> App1[App instance 1]
    LB --> App2[App instance 2]
    LB --> AppN[App instance N]
    App1 --> Redis[(Managed Redis: rate limits, cache, sessions)]
    App2 --> Redis
    AppN --> Redis
    App1 --> Pooler[Database pooler]
    App2 --> Pooler
    AppN --> Pooler
    Pooler --> PG[(PostgreSQL primary)]
    PG --> ReadReplica[(Read replica)]
    PG --> Standby[(Standby for failover)]
    App1 --> Queue[Email queue]
    App2 --> Queue
    AppN --> Queue
    Queue --> Worker[Email workers]
    Worker --> SMTP[Email provider API]
    App1 --> Monitor[Monitoring, logs, traces]
    App2 --> Monitor
    AppN --> Monitor
    Worker --> Monitor
```

## Recommended changes

### 1. App tier: stateless and horizontally scaled

- Keep the app stateless: sessions are signed cookies, so any instance can
  serve any request. Set the same `SECRET_KEY` on every instance.
- Run several app instances behind a load balancer with health checks, or
  keep Vercel serverless and raise concurrency limits.
- If instances sit behind a proxy, add `ProxyFix` so rate limits and logs see
  the real client IP. Without it, all users may share one rate limit.
- Autoscale on CPU, memory, and request latency. Keep a minimum number of
  instances for baseline traffic.

### 2. Rate limits and shared state in Redis

- Set `RATELIMIT_STORAGE_URI` to a managed Redis URL so all instances share
  one counter store.
- Use Redis to cache small session data and user lookups if needed.
- Redis also gives an atomic store for per-account OTP attempt counters
  (closes the M4 limitation).

### 3. Database: pooling, replicas, and failover

- Keep the managed PostgreSQL service and its pooler. Size the pooler for
  the peak connection count.
- Keep login and `session_version` reads on the primary. Replica lag could
  let a logged-out session keep working.
- Send read-heavy queries (dashboard reads, counts) to a read replica when
  needed.
- Keep the session pooler (port 5432) for migrations and admin work.
- Add indexes on hot query paths and review slow queries with
  `pg_stat_statements`.

### 4. Email queue

- Put OTP and reset emails on a queue (for example a managed queue service or
  Redis Streams).
- Let background workers send the email and retry on failure.
- Return the HTTP response without waiting for SMTP.
- Use an email provider API (for example Resend, SendGrid, Amazon SES) instead
  of a personal Gmail account. Gmail App Password accounts have low daily
  limits and are not meant for bulk traffic.
- Keep the OTP hash in the database, not in the queue message.

### 5. CDN and edge

- Serve `style.css` and static assets from a CDN.
- Cache only static files at the CDN. Never cache pages that carry CSRF
  tokens or user data.

### 6. Password hashing cost

- Measure scrypt cost per login and tune parameters for the login rate.
- Rate-limit login per IP and per email before hashing.
- Scale the app tier on CPU so login spikes do not slow other requests.

### 7. Monitoring and tracing

- Add application metrics (request rate, latency, errors), request tracing,
  and error tracking.
- Monitor database connections, pooler saturation, queue depth, and email
  failures.
- Alert on high error rates, slow responses, and email bounce or failure
  spikes.

### 8. Backup and failover

- Use managed backups and point-in-time recovery on PostgreSQL.
- Keep a standby in another availability zone for failover. Keep it separate
  from read replicas.
- Run app instances across zones or regions.
- Test restore and failover regularly.

### 9. Load testing

- Simulate 10,000 concurrent users with a load testing tool.
- Measure response time percentiles, error rate, database load, and queue
  depth.
- Tune pool sizes, worker counts, instance counts, and cache settings from
  the results.

### How cloud computing helps

- **Managed PostgreSQL** handles backups, replicas, and failover.
- **Managed Redis** gives shared rate limits, cache, and queue state.
- **Serverless or autoscaling groups** add and remove app instances on
  demand; you pay for peak capacity only when it is used.
- **Object storage and CDN** move static files off the app servers and closer
  to users.
- **Managed queues and workers** handle email in the background with retries.
- **Managed email API** replaces a single Gmail account and scales sends.
- **Built-in monitoring and logging** reduce operational work.
- **Multiple regions** put the app close to users without running your own
  hardware.

## Summary

The current design works well for a small course project: managed PostgreSQL
on Supabase, serverless Flask on Vercel, and Gmail SMTP. For 10,000 concurrent
users, the main changes are: async email through a queue and an email API,
shared rate limits in Redis, tuned pooling and replicas on PostgreSQL,
horizontal scaling across zones, and full monitoring. These items are
proposed only and are not implemented in this repository.
