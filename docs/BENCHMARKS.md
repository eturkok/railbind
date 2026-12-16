# 0.9 validation evidence

## Local two-site workload

Run `make load-sites` after `make setup`. The command records the source fingerprint in `reports/local-two-site.json`. The fingerprint covers the Python runtime modules and seed catalog. Packaging omits a load report if the source changed.

| Measurement | Observed |
| --- | ---: |
| Requests / audited decisions | 18,000 / 18,000 |
| Unexpected responses | 0 |
| Scheduled requests per second | 100 |
| Elapsed seconds | 179.99 |
| p50 / p95 / p99 | 2.850 / 3.623 / 4.076 ms |
| Scheduling lag p95 | 0.946 ms |

The run used Python 3.14.7 and two ASGI runtime instances in one process with a shared SQLite database and local fixtures. Each batch of four includes two allowed requests, an input block and an output block. Both sites must return their own site header. The numbers exclude network, external model, TLS, gateway and PostgreSQL costs.

Backend SHA-256 for this measurement is `26a855d77e168bd0dd4e3d2ecd527763f94dec9a3375908a05abde6c59b63f4e`.

## PostgreSQL and recovery

[The CI recovery exercise](../backend/tests/ci_failover.py) sends two batches of 200 chat requests through concurrent application instances. It verifies one committed decision per request, confirms the hosts agree, checks failure before dispatch when no writer is available, promotes the synchronized standby, rebuilds the other host from a fresh base backup and returns traffic. CI saves the timing and connection counts in `reports/postgres-drill.json`. The release includes the report generated for the release commit.

The exercise uses TLS and physical replication on a single runner. The reported drill duration includes intentional availability checks and database pool timeouts. Use the [pilot procedure](PILOT.md) to measure actual recovery time, data loss, network latency and independent policy accuracy.
