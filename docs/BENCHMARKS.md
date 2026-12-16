# 0.10 validation evidence

## Local two-site workload

Run `make load-sites` after `make setup`. The command records the source fingerprint in `reports/local-two-site.json`. The fingerprint covers the Python runtime modules and seed catalog. Packaging omits a load report if the source changed.

| Measurement | Observed |
| --- | ---: |
| Requests / committed decisions / digest-verified journal entries | 18,000 / 18,000 / 18,000 |
| Unexpected responses | 0 |
| Scheduled requests per second | 100 |
| Elapsed seconds | 180.0 |
| p50 / p95 / p99 | 3.325 / 4.164 / 4.626 ms |
| Scheduling lag p95 | 1.652 ms |

The run used Python 3.14.7 and two ASGI runtime instances in one process with a shared SQLite database and local fixtures. Each batch of four includes two allowed requests, an input block and an output block. Both sites must return their own site header. The numbers exclude network, external model, TLS, gateway and PostgreSQL costs.

Backend SHA-256 for this measurement is `ed9f8ea6f4bb8234143c678d7ef89c06ea0bdd18886b7a145e32461c78b90ece`.

## Audit delivery

The local workload joins every trace to its durable journal entry and recomputes SHA-256. It excludes external delivery time. The [collector exercise](../backend/tests/ci_delivery_tls.py) uses separate server and client certificates and deliberately loses a response after receiving an event. The [PostgreSQL exercise](../backend/tests/ci_journal.py) tests workload privileges, concurrent leases and receipt-gated cleanup. Both exercises use disposable infrastructure.

## PostgreSQL and recovery

[The CI recovery exercise](../backend/tests/ci_failover.py) sends two batches of 200 chat requests through concurrent application instances. It verifies one committed decision per request, confirms the hosts agree, checks failure before dispatch when no writer is available, promotes the synchronized standby, rebuilds the other host from a fresh base backup and returns traffic. CI saves the timing and connection counts in `reports/postgres-drill.json`. The release includes the report generated for the release commit.

The exercise uses TLS and physical replication on a single runner. The reported drill duration includes intentional availability checks and database pool timeouts. Use the [pilot procedure](PILOT.md) to measure actual recovery time, data loss, network latency and independent policy accuracy.
