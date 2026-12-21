"""
PDF Report Service — Backup Monitoring Lab

Queries Prometheus and PostgreSQL to generate weekly and monthly
compliance reports. Reports are rendered as HTML via Jinja2 and
converted to PDF with WeasyPrint.
"""

import os
import logging
from datetime import datetime, timedelta

import psycopg2
import requests
from flask import Flask, send_file, jsonify, request
from jinja2 import Environment, FileSystemLoader
from weasyprint import HTML

logging.basicConfig(
    level=logging.INFO,
    format='%(asctime)s [%(levelname)s] %(message)s',
    datefmt='%Y-%m-%d %H:%M:%S'
)
logger = logging.getLogger('report-service')

# ---------------------------------------------------------------------------
# Configuration
# ---------------------------------------------------------------------------
PROMETHEUS_URL = os.environ.get('PROMETHEUS_URL', 'http://prometheus:9090')
POSTGRES_HOST = os.environ.get('POSTGRES_HOST', 'postgres')
POSTGRES_PORT = int(os.environ.get('POSTGRES_PORT', '5432'))
POSTGRES_USER = os.environ.get('POSTGRES_USER', 'monitoring')
POSTGRES_PASSWORD = os.environ.get('POSTGRES_PASSWORD', 'changeme')
POSTGRES_DB = os.environ.get('POSTGRES_DB', 'backup_audit')
OUTPUT_DIR = os.environ.get('REPORT_OUTPUT_DIR', '/app/output')

app = Flask(__name__)
jinja_env = Environment(loader=FileSystemLoader('/app/templates'))


# ---------------------------------------------------------------------------
# Prometheus queries
# ---------------------------------------------------------------------------
def prom_query(query: str) -> list:
    """Execute an instant PromQL query and return the result vector."""
    resp = requests.get(
        f'{PROMETHEUS_URL}/api/v1/query',
        params={'query': query},
        timeout=15,
    )
    resp.raise_for_status()
    data = resp.json()
    return data.get('data', {}).get('result', [])


def prom_query_range(query: str, start: datetime, end: datetime, step: str = '1h') -> list:
    """Execute a range PromQL query."""
    resp = requests.get(
        f'{PROMETHEUS_URL}/api/v1/query_range',
        params={
            'query': query,
            'start': start.isoformat(),
            'end': end.isoformat(),
            'step': step,
        },
        timeout=30,
    )
    resp.raise_for_status()
    data = resp.json()
    return data.get('data', {}).get('result', [])


# ---------------------------------------------------------------------------
# PostgreSQL queries
# ---------------------------------------------------------------------------
def get_db_connection():
    return psycopg2.connect(
        host=POSTGRES_HOST,
        port=POSTGRES_PORT,
        user=POSTGRES_USER,
        password=POSTGRES_PASSWORD,
        dbname=POSTGRES_DB,
    )


def get_job_summary(start_date: datetime, end_date: datetime) -> list:
    """Get backup job counts by status for the reporting period."""
    conn = get_db_connection()
    try:
        with conn.cursor() as cur:
            cur.execute("""
                SELECT job_name, status, COUNT(*) as count,
                       AVG(duration_sec) as avg_duration,
                       SUM(data_size_bytes) as total_data
                FROM backup_jobs
                WHERE start_time BETWEEN %s AND %s
                GROUP BY job_name, status
                ORDER BY job_name, status
            """, (start_date, end_date))
            columns = [desc[0] for desc in cur.description]
            return [dict(zip(columns, row)) for row in cur.fetchall()]
    finally:
        conn.close()


def get_storage_trend(start_date: datetime, end_date: datetime) -> list:
    """Get storage usage snapshots for the reporting period."""
    conn = get_db_connection()
    try:
        with conn.cursor() as cur:
            cur.execute("""
                SELECT source, recorded_at, used_bytes, total_bytes, dedup_ratio
                FROM storage_snapshots
                WHERE recorded_at BETWEEN %s AND %s
                ORDER BY recorded_at
            """, (start_date, end_date))
            columns = [desc[0] for desc in cur.description]
            return [dict(zip(columns, row)) for row in cur.fetchall()]
    finally:
        conn.close()


def save_report_record(report_type: str, start_date, end_date, file_path: str):
    """Record report generation in the audit table."""
    conn = get_db_connection()
    try:
        with conn.cursor() as cur:
            cur.execute("""
                INSERT INTO reports (report_type, period_start, period_end, file_path)
                VALUES (%s, %s, %s, %s)
            """, (report_type, start_date, end_date, file_path))
        conn.commit()
    finally:
        conn.close()


# ---------------------------------------------------------------------------
# Report generation
# ---------------------------------------------------------------------------
def generate_report(report_type: str = 'weekly') -> str:
    """Generate a PDF compliance report and return the file path."""
    now = datetime.utcnow()

    if report_type == 'monthly':
        start_date = now.replace(day=1) - timedelta(days=1)
        start_date = start_date.replace(day=1)
        end_date = now.replace(day=1) - timedelta(seconds=1)
    else:
        end_date = now
        start_date = now - timedelta(days=7)

    # Collect data
    job_summary = get_job_summary(start_date, end_date)
    storage_trend = get_storage_trend(start_date, end_date)

    # Current metrics from Prometheus
    current_dd_usage = prom_query('datadomain_filesystem_used_percent')
    current_dd_dedup = prom_query('datadomain_dedup_ratio')
    veeam_job_results = prom_query('veeam_job_last_result')

    # Calculate success rate
    total_jobs = sum(j.get('count', 0) for j in job_summary)
    successful_jobs = sum(j.get('count', 0) for j in job_summary if j.get('status') == 'success')
    success_rate = (successful_jobs / total_jobs * 100) if total_jobs > 0 else 0

    # Render HTML
    template = jinja_env.get_template('report.html')
    html_content = template.render(
        report_type=report_type,
        generated_at=now.strftime('%Y-%m-%d %H:%M UTC'),
        period_start=start_date.strftime('%Y-%m-%d'),
        period_end=end_date.strftime('%Y-%m-%d'),
        job_summary=job_summary,
        storage_trend=storage_trend,
        success_rate=round(success_rate, 1),
        total_jobs=total_jobs,
        current_dd_usage=current_dd_usage,
        current_dd_dedup=current_dd_dedup,
        veeam_results=veeam_job_results,
    )

    # Convert to PDF
    filename = f'backup_report_{report_type}_{now.strftime("%Y%m%d_%H%M%S")}.pdf'
    filepath = os.path.join(OUTPUT_DIR, filename)
    HTML(string=html_content).write_pdf(filepath)

    # Record in audit DB
    save_report_record(report_type, start_date, end_date, filepath)

    logger.info('Report generated: %s', filepath)
    return filepath


# ---------------------------------------------------------------------------
# API routes
# ---------------------------------------------------------------------------
@app.route('/api/health', methods=['GET'])
def health():
    return jsonify({'status': 'ok'})


@app.route('/api/reports/generate', methods=['POST'])
def api_generate_report():
    """Trigger report generation. Optional query param: type=weekly|monthly"""
    report_type = request.args.get('type', 'weekly')
    if report_type not in ('weekly', 'monthly'):
        return jsonify({'error': 'type must be weekly or monthly'}), 400

    try:
        filepath = generate_report(report_type)
        return jsonify({
            'status': 'ok',
            'report_type': report_type,
            'file': os.path.basename(filepath),
        })
    except Exception as e:
        logger.error('Report generation failed: %s', e)
        return jsonify({'status': 'error', 'message': str(e)}), 500


@app.route('/api/reports/latest', methods=['GET'])
def latest_report():
    """Download the most recently generated report."""
    files = sorted(
        [f for f in os.listdir(OUTPUT_DIR) if f.endswith('.pdf')],
        reverse=True,
    )
    if not files:
        return jsonify({'error': 'No reports available'}), 404

    return send_file(
        os.path.join(OUTPUT_DIR, files[0]),
        mimetype='application/pdf',
        as_attachment=True,
        download_name=files[0],
    )


@app.route('/api/reports', methods=['GET'])
def list_reports():
    """List all generated reports."""
    files = sorted(
        [f for f in os.listdir(OUTPUT_DIR) if f.endswith('.pdf')],
        reverse=True,
    )
    return jsonify({'reports': files, 'count': len(files)})


# ---------------------------------------------------------------------------
# Entry point
# ---------------------------------------------------------------------------
def main():
    os.makedirs(OUTPUT_DIR, exist_ok=True)
    port = int(os.environ.get('REPORT_SERVICE_PORT', '5000'))
    logger.info('Starting PDF Report Service on port %d', port)
    app.run(host='0.0.0.0', port=port)


if __name__ == '__main__':
    main()
