# Scaling proposal

This document has two parts: what the app does now, and a proposal for higher
load. The proposal parts are not built or tested in this project.

## Goal

Support about 10,000 concurrent users. Today the app runs as a Vercel
serverless function with Supabase PostgreSQL, Gmail SMTP, and in-memory rate
limiting for each function instance.

## Load assumptions

- 10,000 concurrent sessions at peak.
- Load estimate (assumption): 10,000 users each sending one request every
  10 seconds is about 1,000 requests per second.
- Most requests are reads (dashboard, forms). Writes happen on login, verify,
  and password reset.
- Email sending is slow and must not block request handling.
- Users are spread across regions, but one region is acceptable for a first step.

## What the app does now

- Flask app on Vercel serverless functions (`api/index.py`, `vercel.json`).
  Each request can run on a new function instance.
- PostgreSQL on Supabase through the transaction pooler (port 6543). Prepared
  statements are off for port 6543. On Vercel the app uses `NullPool`, so each
  request opens a new database connection through the pooler.
- Tables are created with Flask-Migrate (Alembic). Migrations run with the
  session pooler (port 5432).
- Sessions are signed cookies (`SECRET_KEY`). OTP and reset state are in the
  `users` table, so they work on any instance.
- Email is sent with Gmail SMTP inside the request. `smtplib` timeout is
  10 seconds. Send errors are handled in the route.
- Rate limits use Flask-Limiter with `RATELIMIT_STORAGE_URI=memory://`. Counts
  are kept in one function instance's memory only.
- Rate limit keys use the client IP from `get_remote_address`.
- Passwords use Werkzeug scrypt hashing.

## Current bottlenecks

- Synchronous email inside the request. Slow SMTP adds seconds to login,
  resend, and forgot-password responses. Response time can reveal whether an
  account exists.
- In-memory rate limiting per function instance. Counts reset when an instance
  stops, and they are not shared between instances.
- On Vercel the app sits behind a proxy. `get_remote_address` can see the
  proxy address, so all users may share one rate limit counter.
- Each request opens a new database connection (no pool on serverless). High
  traffic can use up the pooler connection limit.
- Password hashing (scrypt) uses CPU and memory during login spikes.
- No email queue, retries, or monitoring and alerting.
- One Supabase region. Users far from it see more delay.
- Supabase and Vercel plan limits (connections, function duration, bandwidth)
  cap the load.

## Proposed scaled design

```mermaid
flowchart LR
    User[Users] --> CDN[CDN / static assets]
    User --> LB[Load balancer or serverless platform]
    LB --> App1[App instance 1]
    LB --> App2[App instance 2]
    LB --> AppN[App instance N]
    App1 --> Redis[(Redis: rate limits)]
    App2 --> Redis
    AppN --> Redis
    App1 --> PG[(PostgreSQL primary with shared pooler)]
    App2 --> PG
    AppN --> PG
    PG --> ReadReplica[(PostgreSQL read replica)]
    PG --> Standby[(PostgreSQL standby for failover)]
    App1 --> Queue[Email queue]
    App2 --> Queue
    AppN --> Queue
    Queue --> Worker[Email worker]
    Worker --> SMTP[SMTP provider]
    App1 --> Monitor[Monitoring and logs]
    App2 --> Monitor
    AppN --> Monitor
```

## Proposed changes

### Email queue (not built)

- Put OTP and reset emails on a queue.
- Let background workers send email and retry on failure.
- Return the HTTP response without waiting for SMTP.
- Sending email outside the request also hides account existence from response
  time.

### Shared rate limits and client IP (not built)

- Move rate-limit counters to Redis so limits are shared across instances and
  survive restarts, for example `RATELIMIT_STORAGE_URI=redis://...`.
- Take the client IP from the trusted proxy header (`X-Forwarded-For` on
  Vercel), for example with `ProxyFix` or a key function that reads that
  header. Without this, limits are per proxy address, not per user.
- Add limits per account for login and OTP, not only per IP.

### Database pooling and replicas

- Done now: PostgreSQL, the shared Supabase transaction pooler (port 6543),
  prepared statements off for port 6543, and `NullPool` on Vercel.
- Next: check connection counts under load. Move to a larger database plan if
  the pooler limit is reached.
- Keep login and `session_version` reads on the primary. Replica lag could
  let a logged-out session keep working.
- Send other read-heavy queries to a replica when needed.

### Autoscaling and load balancing

- Serverless functions scale on their own. Set a minimum and maximum number of
  instances in Vercel if needed.
- For a container-based setup, put a load balancer in front of several app
  instances, add health checks, and configure trusted proxy headers
  (`ProxyFix`).
- Keep a minimum number of instances for baseline traffic.

### Sessions

- Sessions are signed cookies, not state held in one process. Every instance
  must use the same `SECRET_KEY`. This is already true on Vercel.

### CDN

- Serve static CSS and images from a CDN or Vercel's static file hosting.
- Cache only static files at the CDN. Never cache pages that carry CSRF
  tokens or user data.

### Monitoring

- Add application metrics, request tracing, and error tracking.
- Monitor database connections, SMTP failures, and function duration.
- Alert on high error rates and slow responses.

### Failover

- Use the managed Supabase backups and point-in-time recovery.
- Keep a standby for failover separate from read replicas.
- Use multiple regions if users are spread across the world.

### Load testing

- Use a load testing tool to simulate 10,000 concurrent users.
- Measure response times, error rates, database connections, and SMTP failures.
- Tune instance limits, database plan, and cache settings based on results.

### How cloud computing helps

- Managed databases handle backups, replicas, and failover.
- Managed Redis provides shared rate limiting.
- Serverless functions or autoscaling groups add and remove app instances.
- Object storage and a CDN reduce load on app servers.
- Managed queues and workers handle email in the background.
- Built-in monitoring and logging reduce operational work.

## Summary

The current design uses serverless Flask, Supabase PostgreSQL, and Gmail SMTP.
It is suitable for small to medium traffic. The main limits are synchronous
email, per-instance rate limits, and one database connection per request. The
steps above are proposed to reach 10,000 concurrent users. They are not
implemented in this repository.