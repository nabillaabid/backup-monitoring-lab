"""
Veeam Prometheus Exporter

Collects backup job metrics from Veeam Agent for Linux REST API
and exposes them as Prometheus metrics on port 9560.
"""

import os
import sys
import time
import logging
import requests
from datetime import datetime
from prometheus_client import start_http_server, Gauge
from urllib3.exceptions import InsecureRequestWarning

requests.packages.urllib3.disable_warnings(InsecureRequestWarning)

logging.basicConfig(
    level=logging.INFO,
    format='%(asctime)s [%(levelname)s] %(message)s',
    datefmt='%Y-%m-%d %H:%M:%S'
)
logger = logging.getLogger('veeam-exporter')

# ---------------------------------------------------------------------------
# Configuration
# ---------------------------------------------------------------------------
VEEAM_API_URL = os.environ.get('VEEAM_API_URL', 'https://localhost:9419/api')
VEEAM_USERNAME = os.environ.get('VEEAM_USERNAME', 'admin')
VEEAM_PASSWORD = os.environ.get('VEEAM_PASSWORD', 'changeme')
EXPORTER_PORT = int(os.environ.get('VEEAM_EXPORTER_PORT', '9560'))
SCRAPE_INTERVAL = int(os.environ.get('VEEAM_SCRAPE_INTERVAL', '60'))

# ---------------------------------------------------------------------------
# Prometheus metrics
# ---------------------------------------------------------------------------
veeam_job_last_result = Gauge(
    'veeam_job_last_result',
    'Last result of backup job (0=Success, 1=Warning, 2=Failed)',
    ['job_name', 'job_type']
)

veeam_job_last_run_timestamp = Gauge(
    'veeam_job_last_run_timestamp',
    'Unix timestamp of last backup job run',
    ['job_name']
)

veeam_job_duration_seconds = Gauge(
    'veeam_job_duration_seconds',
    'Duration of last backup job in seconds',
    ['job_name']
)

veeam_job_data_size_bytes = Gauge(
    'veeam_job_data_size_bytes',
    'Size of data processed by last backup job',
    ['job_name']
)

veeam_repository_total_bytes = Gauge(
    'veeam_repository_total_bytes',
    'Total capacity of backup repository',
    ['repository_name']
)

veeam_repository_free_bytes = Gauge(
    'veeam_repository_free_bytes',
    'Free space on backup repository',
    ['repository_name']
)

veeam_repository_used_bytes = Gauge(
    'veeam_repository_used_bytes',
    'Used space on backup repository',
    ['repository_name']
)

veeam_up = Gauge('veeam_up', 'Whether the Veeam API is reachable (1=up, 0=down)')

# Result code mapping
RESULT_MAP = {
    'Success': 0,
    'Warning': 1,
    'Failed': 2,
    'None': 2,
}


class VeeamCollector:
    """Collects metrics from Veeam Backup & Replication REST API."""

    def __init__(self, api_url: str, username: str, password: str):
        self.api_url = api_url.rstrip('/')
        self.username = username
        self.password = password
        self.session = requests.Session()
        self.session.verify = False
        self.session.headers.update({
            'Accept': 'application/json',
            'Content-Type': 'application/json',
        })
        self._token = None
        self._token_expiry = 0

    def _authenticate(self):
        """Obtain or refresh session token."""
        if self._token and time.time() < self._token_expiry:
            return

        url = f'{self.api_url}/oauth2/token'
        data = {
            'grant_type': 'password',
            'username': self.username,
            'password': self.password,
        }
        resp = self.session.post(url, data=data, timeout=15)
        resp.raise_for_status()
        body = resp.json()
        self._token = body['access_token']
        self._token_expiry = time.time() + body.get('expires_in', 900) - 60
        self.session.headers['Authorization'] = f'Bearer {self._token}'
        logger.info('Authenticated to Veeam API')

    def _get(self, path: str) -> dict:
        """Authenticated GET request."""
        self._authenticate()
        resp = self.session.get(f'{self.api_url}{path}', timeout=30)
        resp.raise_for_status()
        return resp.json()

    def _parse_timestamp(self, ts_string: str) -> float:
        """Parse ISO timestamp to Unix epoch."""
        if not ts_string:
            return 0
        try:
            dt = datetime.fromisoformat(ts_string.replace('Z', '+00:00'))
            return dt.timestamp()
        except (ValueError, AttributeError):
            return 0

    def collect_jobs(self):
        """Collect backup job metrics from sessions endpoint."""
        jobs = self._get('/v1/jobs')
        if not jobs or 'data' not in jobs:
            logger.warning('No job data returned from API')
            return

        for job in jobs.get('data', []):
            job_name = job.get('name', 'unknown')
            job_type = job.get('type', 'unknown')
            last_result = RESULT_MAP.get(job.get('lastResult', 'None'), 2)
            last_run = self._parse_timestamp(job.get('lastRun'))

            veeam_job_last_result.labels(
                job_name=job_name,
                job_type=job_type
            ).set(last_result)

            veeam_job_last_run_timestamp.labels(job_name=job_name).set(last_run)

        # Session details for duration and data size
        sessions = self._get('/v1/sessions?limit=50&orderColumn=CreationTime&orderAsc=false')
        seen_jobs = set()
        for session in sessions.get('data', []):
            job_name = session.get('name', 'unknown')
            if job_name in seen_jobs:
                continue
            seen_jobs.add(job_name)

            start_ts = self._parse_timestamp(session.get('creationTime'))
            end_ts = self._parse_timestamp(session.get('endTime'))
            if start_ts and end_ts:
                duration = max(0, end_ts - start_ts)
                veeam_job_duration_seconds.labels(job_name=job_name).set(duration)

            progress = session.get('progress', {})
            data_size = progress.get('processedSize', 0)
            if data_size:
                veeam_job_data_size_bytes.labels(job_name=job_name).set(data_size)

    def collect_repositories(self):
        """Collect repository capacity metrics."""
        repos = self._get('/v1/backupInfrastructure/repositories')
        for repo in repos.get('data', []):
            repo_name = repo.get('name', 'unknown')
            capacity = repo.get('capacityGB', 0) * (1024 ** 3)
            free = repo.get('freeGB', 0) * (1024 ** 3)
            used = capacity - free

            veeam_repository_total_bytes.labels(repository_name=repo_name).set(capacity)
            veeam_repository_free_bytes.labels(repository_name=repo_name).set(free)
            veeam_repository_used_bytes.labels(repository_name=repo_name).set(used)

    def collect(self):
        """Run a full collection cycle."""
        try:
            self.collect_jobs()
            self.collect_repositories()
            veeam_up.set(1)
            logger.debug('Collection cycle completed')
        except requests.exceptions.ConnectionError:
            logger.warning('Cannot reach Veeam API at %s', self.api_url)
            veeam_up.set(0)
        except requests.exceptions.HTTPError as e:
            logger.error('HTTP error from Veeam API: %s', e)
            veeam_up.set(0)
            self._token = None  # force re-auth on next cycle
        except Exception as e:
            logger.error('Unexpected error during collection: %s', e)
            veeam_up.set(0)


def main():
    logger.info('Starting Veeam Exporter on port %d (scrape every %ds)', EXPORTER_PORT, SCRAPE_INTERVAL)
    logger.info('Veeam API target: %s', VEEAM_API_URL)
    start_http_server(EXPORTER_PORT)

    collector = VeeamCollector(VEEAM_API_URL, VEEAM_USERNAME, VEEAM_PASSWORD)

    while True:
        collector.collect()
        time.sleep(SCRAPE_INTERVAL)


if __name__ == '__main__':
    main()
