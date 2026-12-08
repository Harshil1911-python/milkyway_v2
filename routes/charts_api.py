"""Dashboard chart data API."""
from datetime import datetime, timedelta
from flask import Blueprint

from core.db import connect, init_app_tables

charts_bp = Blueprint("charts_api", __name__)


@charts_bp.route("/api/charts")
def api_charts():
    init_app_tables()
    conn = connect()
    try:
        labels, mem_counts, req_counts = [], [], []
        today = datetime.utcnow().date()
        for i in range(13, -1, -1):
            d = today - timedelta(days=i)
            labels.append(d.strftime("%b %d"))
            day = d.isoformat()
            m = conn.execute(
                "SELECT COUNT(*) FROM memories WHERE date(created_at)=?", (day,)
            ).fetchone()[0]
            a = conn.execute(
                "SELECT COUNT(*) FROM activities WHERE date(created_at)=?", (day,)
            ).fetchone()[0]
            mem_counts.append(m)
            req_counts.append(a)
        cum, total = [], 0
        for c in mem_counts:
            total += c
            cum.append(total)
        if total == 0:
            n = conn.execute("SELECT COUNT(*) FROM memories").fetchone()[0]
            if n:
                cum = [max(0, n - (13 - i)) for i in range(14)]
        return {
            "ok": True,
            "memory_labels": labels,
            "memory_counts": cum,
            "request_labels": labels,
            "request_counts": req_counts,
        }
    finally:
        conn.close()
