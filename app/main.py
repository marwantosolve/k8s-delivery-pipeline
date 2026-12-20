"""A small task API used to demonstrate an end-to-end delivery pipeline.

Every setting comes from the environment, so the same image runs locally, on
minikube, and anywhere else. Nothing is hard-coded to one machine.
"""
from __future__ import annotations

import logging
import os
import time
import uuid
from datetime import datetime, timezone
from typing import Dict, List, Optional

from fastapi import FastAPI, Header, HTTPException, Request, Response
from prometheus_client import (
    CONTENT_TYPE_LATEST,
    Counter,
    Gauge,
    Histogram,
    generate_latest,
)
from pydantic import BaseModel, Field

# ---------------------------------------------------------------------------
# Configuration: in Kubernetes these arrive from a ConfigMap (plain values)
# and a Secret (the API token). Locally they come from the shell or .env.
# ---------------------------------------------------------------------------
APP_ENV = os.getenv("APP_ENV", "local")
APP_VERSION = os.getenv("APP_VERSION", "1.0.0")
LOG_LEVEL = os.getenv("LOG_LEVEL", "INFO").upper()
MAX_TASKS = int(os.getenv("MAX_TASKS", "100"))
API_TOKEN = os.getenv("API_TOKEN", "")

logging.basicConfig(level=LOG_LEVEL, format="%(asctime)s %(levelname)s %(name)s %(message)s")
log = logging.getLogger("task-api")

app = FastAPI(title="k8s-delivery-pipeline", version=APP_VERSION)

# ---------------------------------------------------------------------------
# Metrics. These four are what the Grafana dashboard reads through Prometheus.
# Labels are deliberately low-cardinality: the route template ("/api/tasks/{task_id}")
# is used instead of the raw URL, so ids never explode the label set.
# ---------------------------------------------------------------------------
REQUEST_COUNT = Counter(
    "http_requests_total",
    "Total HTTP requests.",
    ["method", "path", "status"],
)
REQUEST_LATENCY = Histogram(
    "http_request_duration_seconds",
    "HTTP request latency in seconds.",
    ["method", "path"],
    buckets=(0.005, 0.01, 0.025, 0.05, 0.1, 0.25, 0.5, 1.0, 2.5, 5.0),
)
REQUESTS_IN_PROGRESS = Gauge(
    "http_requests_in_progress",
    "HTTP requests currently being served.",
)
TASKS_STORED = Gauge(
    "tasks_stored",
    "Number of tasks currently stored in memory.",
)


@app.middleware("http")
async def observe_requests(request: Request, call_next):
    """Time every request and count it by method, route and status."""
    REQUESTS_IN_PROGRESS.inc()
    started = time.perf_counter()
    status = 500
    try:
        response = await call_next(request)
        status = response.status_code
        return response
    finally:
        route = request.scope.get("route")
        template = getattr(route, "path", None) or "unmatched"
        REQUEST_COUNT.labels(request.method, template, status).inc()
        REQUEST_LATENCY.labels(request.method, template).observe(time.perf_counter() - started)
        REQUESTS_IN_PROGRESS.dec()


# ---------------------------------------------------------------------------
# Models
# ---------------------------------------------------------------------------
class TaskIn(BaseModel):
    title: str = Field(min_length=1, max_length=120)
    priority: int = Field(default=3, ge=1, le=5)


class Task(BaseModel):
    id: str
    title: str
    priority: int
    done: bool = False
    created_at: str


# In-memory store. On purpose: this project is about the delivery pipeline,
# not about persistence. Restarting a pod empties it.
TASKS: Dict[str, Task] = {}


def require_token(x_api_token: Optional[str]) -> None:
    """Writes need the token that lives in the Kubernetes Secret."""
    if not API_TOKEN:
        raise HTTPException(status_code=503, detail="API_TOKEN is not configured on the server")
    if x_api_token != API_TOKEN:
        raise HTTPException(status_code=401, detail="Missing or invalid X-API-Token header")


# ---------------------------------------------------------------------------
# Endpoints
# ---------------------------------------------------------------------------
@app.get("/health", tags=["ops"])
def health() -> dict:
    """Liveness: is the process up? Never touches dependencies."""
    return {"status": "ok", "version": APP_VERSION, "env": APP_ENV}


@app.get("/ready", tags=["ops"])
def ready() -> dict:
    """Readiness: should this pod receive traffic?"""
    return {"status": "ready", "tasks": len(TASKS)}


@app.get("/api/tasks", response_model=List[Task], tags=["tasks"])
def list_tasks(limit: int = 50) -> List[Task]:
    items = sorted(TASKS.values(), key=lambda t: t.created_at, reverse=True)
    return items[: max(0, limit)]


@app.post("/api/tasks", response_model=Task, status_code=201, tags=["tasks"])
def create_task(task: TaskIn, x_api_token: Optional[str] = Header(default=None)) -> Task:
    require_token(x_api_token)
    if len(TASKS) >= MAX_TASKS:
        raise HTTPException(status_code=409, detail=f"task limit reached ({MAX_TASKS})")
    created = Task(
        id=str(uuid.uuid4()),
        title=task.title,
        priority=task.priority,
        created_at=datetime.now(timezone.utc).isoformat(timespec="seconds"),
    )
    TASKS[created.id] = created
    TASKS_STORED.set(len(TASKS))
    log.info("task created id=%s", created.id)
    return created


@app.get("/api/tasks/{task_id}", response_model=Task, tags=["tasks"])
def get_task(task_id: str) -> Task:
    task = TASKS.get(task_id)
    if task is None:
        raise HTTPException(status_code=404, detail="task not found")
    return task


@app.delete("/api/tasks/{task_id}", status_code=204, tags=["tasks"])
def delete_task(task_id: str, x_api_token: Optional[str] = Header(default=None)) -> Response:
    require_token(x_api_token)
    if TASKS.pop(task_id, None) is None:
        raise HTTPException(status_code=404, detail="task not found")
    TASKS_STORED.set(len(TASKS))
    return Response(status_code=204)


@app.get("/api/stats", tags=["tasks"])
def stats() -> dict:
    return {
        "total": len(TASKS),
        "done": sum(1 for t in TASKS.values() if t.done),
        "max_tasks": MAX_TASKS,
        "env": APP_ENV,
    }


@app.get("/metrics", tags=["ops"])
def metrics() -> Response:
    """Prometheus scrapes this every 15 seconds."""
    return Response(generate_latest(), media_type=CONTENT_TYPE_LATEST)
