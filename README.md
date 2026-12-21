# Backup Monitoring Lab

A monitoring stack for enterprise backup environments, built on Rocky Linux 9 with Contabo VPS infrastructure.

## Purpose

End-to-end backup monitoring and reporting:
- **Real-time metrics** via Prometheus custom exporters
- **Dashboards** via Grafana (backup success/failure, RPO/RTO tracking, storage capacity)
- **Audit history** via PostgreSQL
- **Automated PDF reports** for compliance and management review

The Data Domain component uses a simulator that responds like Dell's real REST API, so the full pipeline can be tested without physical hardware.

## Architecture

```
┌──────────────────────────────────────────────────────┐
│                    VPS 1 — Monitoring                 │
│  ┌─────────┐  ┌──────────┐  ┌──────────┐            │
│  │Prometheus│→ │ Grafana  │  │PostgreSQL│            │
│  └────▲────┘  └──────────┘  └──────────┘            │
│       │        ┌──────────────────┐                  │
│       │        │ PDF Report Svc   │                  │
│       │        └──────────────────┘                  │
│       │                                              │
│  ┌────┴──────────────┐  ┌────────────────────┐       │
│  │ Veeam Exporter    │  │ DD Simulator Exp.  │       │
│  └────▲──────────────┘  └────────▲───────────┘       │
└───────┼──────────────────────────┼───────────────────┘
        │                          │
┌───────┼──────────┐  ┌───────────┼────────────────────┐
│  VPS 2 — Workload │  │  VPS 3 — Backup Target        │
│  ┌────────────┐   │  │  ┌──────────────────────┐     │
│  │ PostgreSQL │   │  │  │ Veeam Agent (Repo)   │     │
│  │ Tomcat App │   │  │  │ DD Simulator (API)   │     │
│  │ Veeam Agent│   │  │  └──────────────────────┘     │
│  └────────────┘   │  │                                │
└───────────────────┘  └────────────────────────────────┘
```

## Infrastructure

| VPS | Role | Specs | OS |
|-----|------|-------|----|
| VPS 1 | Monitoring & Reporting | 8 GB RAM, 4 vCPU, 200 GB SSD | Rocky Linux 9 |
| VPS 2 | Server to Backup | 8 GB RAM, 4 vCPU, 200 GB SSD | Rocky Linux 9 |
| VPS 3 | Backup Target/Repository | 4 GB RAM, 2 vCPU, 400 GB SSD | Rocky Linux 9 |

Estimated cost: ~30-35 EUR/month on Contabo.

## Repository Structure

```
backup-monitoring-lab/
├── exporters/
│   ├── veeam-exporter/        # Custom Prometheus exporter for Veeam metrics
│   └── datadomain-simulator/  # Data Domain mock API + Prometheus exporter
├── prometheus/                 # Prometheus configuration and alert rules
├── grafana/
│   ├── dashboards/            # Dashboard JSON definitions
│   └── provisioning/          # Auto-provisioning config (datasources, dashboards)
├── reports/                   # Python PDF report generation service
├── infra/
│   ├── ansible/               # Playbooks for VPS provisioning
│   └── scripts/               # Setup and utility scripts
├── docs/                      # Architecture docs, runbooks
├── docker-compose.yml         # Full stack deployment (VPS 1)
└── .env.example               # Environment variables template
```

## Quick Start

```bash
# 1. Clone
git clone https://github.com/<your-user>/backup-monitoring-lab.git
cd backup-monitoring-lab

# 2. Configure
cp .env.example .env
# Edit .env with your VPS IPs, credentials and settings

# 3. Deploy the monitoring stack on VPS 1
docker compose up -d

# 4. Open Grafana
# http://<vps1-ip>:3000
```

## Components

### Veeam Exporter
Custom Python exporter that collects backup job metrics from Veeam Agent for Linux via its REST API: job result, duration, data size, repository capacity. Exposed as standard Prometheus metrics on port 9560.

### Data Domain Simulator
Python service that simulates Dell Data Domain's REST API with realistic, time-drifting metrics — storage usage, deduplication and compression ratios, replication lag, active backup streams. Includes a built-in Prometheus exporter on port 9561. Allows testing the full monitoring pipeline without physical DD hardware.

### PDF Report Service
Flask + WeasyPrint service that queries Prometheus and PostgreSQL to generate weekly and monthly compliance reports: backup success rates, RPO adherence, storage trends.

### Grafana Dashboards
Pre-built dashboards:
- **Backup Overview** — job status, success rate, duration trends
- **Storage Capacity** — usage, growth projection, deduplication ratio
- **RPO/RTO Compliance** — SLA tracking with alerting thresholds
- **Data Domain Health** — replication, streams, filesystem usage

### Alert Rules
Prometheus alerting rules:
- Backup job failure
- RPO breach (no backup in 25+ hours)
- Data Domain storage above 85%
- Replication lag exceeding 1 hour
- Exporter unreachable

## Tech Stack

- **Rocky Linux 9** — all servers
- **Prometheus 2.51** — metrics collection and alerting
- **Grafana 10.4** — dashboards and visualization
- **PostgreSQL 15** — audit history and report data
- **Python 3.11** — exporters and report service
- **Docker / Docker Compose** — containerized deployment on VPS 1
- **Veeam Agent for Linux** — backup agent (trial license)

## Roadmap

- [ ] Grafana dashboard JSON exports
- [ ] Alertmanager integration (email, Slack)
- [ ] NetBackup exporter
- [ ] Commvault exporter
- [ ] SNMP exporter for physical Data Domain appliances
- [ ] Terraform provisioning for Contabo VPS
- [ ] Ansible playbooks for VPS 2 and VPS 3

## Security

Lab environment only. All data is synthetic. No client names, production server names, or real configurations are present in this repository.

## License

MIT
