"""
Data Domain Simulator + Prometheus Exporter

Simulates Dell Data Domain REST API responses with realistic,
time-drifting metrics. Exposes Prometheus metrics on a separate port.

Endpoints mirror the real DD REST API v1.0 structure so that dashboards
and exporters built against this simulator work against real hardware
with minimal changes.
"""

import os
import time
import random
import threading
import logging
from flask import Flask, jsonify, request
from prometheus_client import start_http_server, Gauge

logging.basicConfig(
    level=logging.INFO,
    format='%(asctime)s [%(levelname)s] %(message)s',
    datefmt='%Y-%m-%d %H:%M:%S'
)
logger = logging.getLogger('dd-simulator')

# ---------------------------------------------------------------------------
# Configuration
# ---------------------------------------------------------------------------
SIMULATOR_PORT = int(os.environ.get('DD_SIMULATOR_PORT', '8443'))
EXPORTER_PORT = int(os.environ.get('DD_EXPORTER_PORT', '9561'))
CAPACITY_TB = float(os.environ.get('DD_SIMULATED_CAPACITY_TB', '50'))
USED_PCT = float(os.environ.get('DD_SIMULATED_USED_PCT', '62'))

# ---------------------------------------------------------------------------
# Prometheus metrics
# ---------------------------------------------------------------------------
dd_fs_used_pct = Gauge('datadomain_filesystem_used_percent', 'Filesystem used percentage')
dd_fs_total_bytes = Gauge('datadomain_filesystem_total_bytes', 'Total filesystem capacity in bytes')
dd_fs_used_bytes = Gauge('datadomain_filesystem_used_bytes', 'Used filesystem space in bytes')
dd_compression_ratio = Gauge('datadomain_compression_ratio', 'Global compression ratio')
dd_dedup_ratio = Gauge('datadomain_dedup_ratio', 'Global deduplication ratio')
dd_active_streams = Gauge('datadomain_active_streams', 'Number of active backup streams')
dd_replication_lag = Gauge('datadomain_replication_lag_seconds', 'Replication lag in seconds')
dd_up = Gauge('datadomain_up', 'Whether the Data Domain simulator is running')

# ---------------------------------------------------------------------------
# Simulated state — values drift over time to look realistic
# ---------------------------------------------------------------------------
state = {
    'capacity_bytes': CAPACITY_TB * (1024 ** 4),
    'used_pct': USED_PCT,
    'compression_ratio': 2.8,
    'dedup_ratio': 18.5,
    'active_streams': 4,
    'replication_lag_s': 120,
    'uptime_start': time.time(),
}


def drift_metrics():
    """Background thread: slowly drift metric values to simulate real behavior."""
    while True:
        state['used_pct'] += random.uniform(-0.05, 0.08)
        state['used_pct'] = max(10.0, min(95.0, state['used_pct']))

        state['active_streams'] = max(0, min(32, state['active_streams'] + random.randint(-1, 1)))
        state['replication_lag_s'] = max(0, state['replication_lag_s'] + random.randint(-30, 30))

        state['compression_ratio'] = max(1.0, state['compression_ratio'] + random.uniform(-0.02, 0.02))
        state['dedup_ratio'] = max(1.0, state['dedup_ratio'] + random.uniform(-0.1, 0.1))

        # Push to Prometheus gauges
        used_bytes = state['capacity_bytes'] * (state['used_pct'] / 100.0)
        dd_fs_used_pct.set(round(state['used_pct'], 2))
        dd_fs_total_bytes.set(state['capacity_bytes'])
        dd_fs_used_bytes.set(used_bytes)
        dd_compression_ratio.set(round(state['compression_ratio'], 2))
        dd_dedup_ratio.set(round(state['dedup_ratio'], 1))
        dd_active_streams.set(state['active_streams'])
        dd_replication_lag.set(state['replication_lag_s'])
        dd_up.set(1)

        time.sleep(30)


# ---------------------------------------------------------------------------
# Flask app — simulates DD REST API v1.0
# ---------------------------------------------------------------------------
app = Flask(__name__)


def _uptime_string():
    elapsed = int(time.time() - state['uptime_start'])
    days = elapsed // 86400
    hours = (elapsed % 86400) // 3600
    minutes = (elapsed % 3600) // 60
    seconds = elapsed % 60
    return f'{days} days, {hours:02d}:{minutes:02d}:{seconds:02d}'


@app.route('/rest/v1.0/system', methods=['GET'])
def system_info():
    return jsonify({
        'name': 'dd-simulator-lab',
        'model': 'DD6300',
        'serialno': 'LAB0001',
        'version': '7.7.4.0-123456',
        'uptime': _uptime_string(),
    })


@app.route('/rest/v1.0/dd-systems/0/file-systems/0', methods=['GET'])
def filesystem():
    used_bytes = state['capacity_bytes'] * (state['used_pct'] / 100.0)
    avail_bytes = state['capacity_bytes'] - used_bytes
    return jsonify({
        'physical_capacity': {
            'total': f'{CAPACITY_TB:.1f} TiB',
            'used': f'{used_bytes / (1024 ** 4):.2f} TiB',
            'available': f'{avail_bytes / (1024 ** 4):.2f} TiB',
            'used_percent': round(state['used_pct'], 2),
        },
        'compression_factor': round(state['compression_ratio'], 2),
        'dedup_factor': round(state['dedup_ratio'], 1),
    })


@app.route('/rest/v1.0/dd-systems/0/stats/active-streams', methods=['GET'])
def active_streams():
    return jsonify({
        'active_streams': state['active_streams'],
    })


@app.route('/rest/v1.0/dd-systems/0/replication', methods=['GET'])
def replication():
    lag = state['replication_lag_s']
    return jsonify({
        'lag_seconds': lag,
        'status': 'normal' if lag < 3600 else 'lagging',
    })


@app.route('/rest/v1.0/dd-systems/0/alerts', methods=['GET'])
def alerts():
    alert_list = []
    if state['used_pct'] > 85:
        alert_list.append({
            'severity': 'warning',
            'message': f'Filesystem usage at {state["used_pct"]:.1f}%',
            'component': 'filesystem',
        })
    if state['replication_lag_s'] > 3600:
        alert_list.append({
            'severity': 'warning',
            'message': f'Replication lag {state["replication_lag_s"]}s exceeds threshold',
            'component': 'replication',
        })
    return jsonify({'alerts': alert_list, 'count': len(alert_list)})


@app.route('/api/health', methods=['GET'])
def health():
    return jsonify({'status': 'ok'})


# ---------------------------------------------------------------------------
# Entry point
# ---------------------------------------------------------------------------
def main():
    logger.info('Starting DD Exporter on port %d', EXPORTER_PORT)
    start_http_server(EXPORTER_PORT)

    drift_thread = threading.Thread(target=drift_metrics, daemon=True)
    drift_thread.start()
    logger.info('Metric drift thread started (30s interval)')

    logger.info('Starting DD Simulator REST API on port %d', SIMULATOR_PORT)
    app.run(host='0.0.0.0', port=SIMULATOR_PORT)


if __name__ == '__main__':
    main()
