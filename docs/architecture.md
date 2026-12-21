# Architecture

## Overview

Production-grade monitoring stack for backup infrastructure, designed for environments running Veeam and Dell Data Domain (or equivalent).

## Design Principles

1. **Modularity** — each exporter is an independent service; add or remove backup tools without touching the rest of the stack
2. **Standards-based** — Prometheus metrics format, Grafana dashboards, SQL audit trail
3. **Portable** — Docker Compose for easy replication; Rocky Linux 9 as the enterprise standard
4. **Secure by default** — no production data, generic lab configuration only

## Data Flow

```
Veeam Agent (VPS 2)
  └─→ Veeam Exporter (VPS 1) ──→ Prometheus ──→ Grafana Dashboards
                                      │
DD Simulator (VPS 3)                  │
  └─→ DD Exporter (VPS 1) ────→ Prometheus ──→ Alert Rules
                                      │
                                      ├──→ PDF Report Service
                                      │         │
                                      └──→ PostgreSQL (Audit)
                                              │
                                              └──→ PDF Report Service
```

## Port Map

| Service             | Port  | Protocol |
|---------------------|-------|----------|
| Prometheus          | 9090  | HTTP     |
| Grafana             | 3000  | HTTP     |
| PostgreSQL          | 5432  | TCP      |
| Veeam Exporter      | 9560  | HTTP     |
| DD Simulator API    | 8443  | HTTP     |
| DD Exporter         | 9561  | HTTP     |
| PDF Report Service  | 5000  | HTTP     |

## VPS Layout

### VPS 1 — Monitoring & Reporting (8 GB RAM, 4 vCPU, 200 GB SSD)
All monitoring services run as Docker containers via docker-compose:
- Prometheus (metrics store + alerting engine)
- Grafana (dashboards)
- PostgreSQL (audit history)
- Veeam Exporter (custom Python exporter)
- DD Simulator + Exporter (mock Data Domain API + Prometheus exporter)
- PDF Report Service (Flask + WeasyPrint)

### VPS 2 — Workload (8 GB RAM, 4 vCPU, 200 GB SSD)
Simulates a production server to protect:
- PostgreSQL (or Oracle XE) as a sample database with synthetic data
- Apache Tomcat as a sample application server
- Veeam Agent for Linux installed as backup source

### VPS 3 — Backup Target (4 GB RAM, 2 vCPU, 400 GB SSD)
Receives and stores backups:
- Veeam Agent for Linux configured as a hardened backup repository
- Data Domain Simulator can optionally run here instead of VPS 1

## Metrics Collected

### From Veeam (via custom exporter)
- `veeam_job_last_result` — last backup result per job (0/1/2)
- `veeam_job_last_run_timestamp` — when each job last ran
- `veeam_job_duration_seconds` — how long each job took
- `veeam_job_data_size_bytes` — data volume processed
- `veeam_repository_total_bytes` / `used_bytes` / `free_bytes` — repo capacity
- `veeam_up` — API reachability

### From Data Domain (via simulator exporter)
- `datadomain_filesystem_used_percent` — storage usage percentage
- `datadomain_filesystem_total_bytes` / `used_bytes` — raw capacity
- `datadomain_compression_ratio` — global compression
- `datadomain_dedup_ratio` — global deduplication
- `datadomain_active_streams` — concurrent backup streams
- `datadomain_replication_lag_seconds` — replication delay
- `datadomain_up` — simulator health

## Adding a New Exporter

To add support for another backup tool (NetBackup, Commvault, etc.):

1. Create a new directory under `exporters/`
2. Write a Python exporter following the same pattern as `veeam-exporter/`
3. Add a `Dockerfile` and `requirements.txt`
4. Add a service block in `docker-compose.yml`
5. Add a scrape config in `prometheus/prometheus.yml`
6. Create corresponding Grafana dashboard JSON in `grafana/dashboards/`

## Network Security

In production, the following should be locked down:
- Prometheus and PostgreSQL should not be exposed externally
- Grafana should sit behind a reverse proxy with TLS
- Exporter ports should only accept connections from the Prometheus server
- VPS-to-VPS communication should go through a VPN or private network
