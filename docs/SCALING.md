# Scaling proposal

This document is a proposal. It is not built or tested in this project.

## Goal

Support about 10,000 concurrent users. The current app runs on one machine with
SQLite and in-memory rate limiting.

## Load assumptions

- 10,000 concurrent sessions at peak.
- Load estimate (assumption): 10,000 users each sending one request every
  10 seconds is about 1,000 requests per second.
- Most requests are reads (dashboard, forms). Writes happen on login, verify,
  and password reset.
- Email sending is slow and must not block request handling.
- Users are spread across regions, but one region is acceptable for a first step.

## Current bottlenecks

- SQLite file database and single writer.
- In-memory rate limiter on one process.
- Synchronous email sending inside the request. Response time can reveal
  whether an account exists.
- Password hashing (scrypt) uses CPU and memory during login spikes.
- Single application process and single machine.

## Proposed scaled design

```mermaid
flowchart LR
    User[Users] --> CDN[CDN / static assets]
    User --> LB[Load balancer]
    LB --> App1[App instance 1]
    LB --> App2[App instance 2]
    LB --> AppN[App instance N]
    App1 --> Redis[(Redis: sessions and rate limits)]
    App2 --> Redis
    AppN --> Redis
    App1 --> PG[(PostgreSQL primary)]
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

### Load balancing

- Put a load balancer in front of several app instances.
- Use health checks to remove unhealthy instances.
- Behind a load balancer, configure trusted proxy headers (ProxyFix). If
  not, all users may share one rate limit.

### Autoscaling

- Scale app instances based on CPU, memory, and request latency.
- Keep a minimum number of instances for baseline traffic.

### Sessions and rate limits

- Sessions are signed cookies, not state held in one process. Every instance
  must use the same `SECRET_KEY`.
- Move rate-limit counters to Redis so limits are shared across instances.

### PostgreSQL pooling and replicas

- Move from SQLite to PostgreSQL.
- Use a shared pooler such as PgBouncer, not only a pool per instance.
- Keep login and `session_version` reads on the primary. Replica lag could
  let a logged-out session keep working.
- Send other read-heavy queries to a replica when needed.
- This is proposed only; PostgreSQL is not tested in this project.

### Email queue

- Put OTP and reset emails on a queue.
- Let background workers send email and retry on failure.
- Return the HTTP response without waiting for SMTP.

### CDN

- Serve static CSS and images from a CDN.
- Cache only static files at the CDN. Never cache pages that carry CSRF
  tokens.

### Monitoring

- Add application metrics, request tracing, and error tracking.
- Monitor database connections, queue depth, and email failures.
- Alert on high error rates and slow responses.

### Failover

- Use a managed PostgreSQL service with automated backups.
- Keep a standby for failover separate from read replicas.
- Place app instances and the standby in another availability zone.
- Use multiple app instances across zones.

### Load testing

- Use a load testing tool to simulate 10,000 concurrent users.
- Measure response times, error rates, and database load.
- Tune connection pools, worker counts, and cache settings based on results.

### How cloud computing helps

- Managed databases handle backups, replicas, and failover.
- Managed Redis provides shared state and rate limiting.
- Autoscaling groups add and remove app instances.
- Object storage and CDN reduce load on app servers.
- Managed queues and workers handle email in the background.
- Built-in monitoring and logging reduce operational work.

## Summary

The current design is suitable for small traffic. The items above are proposed
steps to reach 10,000 concurrent users. They are not implemented in this
repository.
