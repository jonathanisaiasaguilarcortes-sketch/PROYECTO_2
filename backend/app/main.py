import logging
import time
from contextlib import asynccontextmanager
from datetime import datetime, timezone

from fastapi import Depends, FastAPI, HTTPException, Request, Response
from fastapi.responses import JSONResponse
from opentelemetry import metrics
from pydantic import BaseModel, ConfigDict, Field
from sqlalchemy import select, text
from sqlalchemy.orm import Session

from .db import Task, engine, get_session, init_db
from .telemetry import setup_logging, setup_telemetry

setup_logging()
logger = logging.getLogger("app")


@asynccontextmanager
async def lifespan(_: FastAPI):
    init_db()
    logger.info("Aplicación iniciada", extra={"event": "startup"})
    yield
    logger.info("Aplicación detenida", extra={"event": "shutdown"})


app = FastAPI(title="Gestor de Tareas", version="1.0.0", lifespan=lifespan)
setup_telemetry(app, engine)

# ---- Métricas por endpoint (latencia, volumen y errores) ----
meter = metrics.get_meter("tareas-backend")
REQ_DURATION = meter.create_histogram(
    "http_request_duration_ms", unit="ms", description="Tiempo de respuesta por endpoint"
)
REQ_COUNT = meter.create_counter("http_requests_total", description="Peticiones por endpoint")
REQ_ERRORS = meter.create_counter(
    "http_errors_total", description="Respuestas HTTP con statusCode >= 400"
)


@app.middleware("http")
async def observability_middleware(request: Request, call_next):
    start = time.perf_counter()
    timestamp = datetime.now(timezone.utc).isoformat()
    status_code = 500
    try:
        response = await call_next(request)
        status_code = response.status_code
        return response
    finally:
        duration_ms = (time.perf_counter() - start) * 1000
        route = request.scope.get("route")
        endpoint = getattr(route, "path", request.url.path)
        attrs = {"method": request.method, "endpoint": endpoint, "statusCode": status_code}
        REQ_DURATION.record(duration_ms, attrs)
        REQ_COUNT.add(1, attrs)
        if status_code >= 400:
            REQ_ERRORS.add(1, attrs)
        if endpoint != "/api/health":
            logger.info(
                "%s %s -> %s (%.1f ms)",
                request.method, endpoint, status_code, duration_ms,
                extra={
                    "event": "http_request",
                    "http_method": request.method,
                    "endpoint": endpoint,
                    "statusCode": status_code,
                    "duration_ms": round(duration_ms, 2),
                    "request_timestamp": timestamp,
                },
            )


@app.exception_handler(Exception)
async def unhandled_exception(request: Request, exc: Exception):
    logger.exception(
        "Excepción no controlada en %s %s", request.method, request.url.path,
        extra={"event": "exception", "exception_type": type(exc).__name__},
    )
    return JSONResponse(status_code=500, content={"detail": "Error interno del servidor"})


# ---- Esquemas ----
class TaskIn(BaseModel):
    title: str = Field(min_length=1, max_length=200)


class TaskUpdate(BaseModel):
    title: str | None = Field(default=None, min_length=1, max_length=200)
    done: bool | None = None


class TaskOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    id: int
    title: str
    done: bool
    created_at: datetime


def _get_or_404(session: Session, task_id: int) -> Task:
    task = session.get(Task, task_id)
    if task is None:
        raise HTTPException(status_code=404, detail="Tarea no encontrada")
    return task


# ---- Endpoints ----
@app.get("/api/health")
def health(session: Session = Depends(get_session)):
    session.execute(text("SELECT 1"))
    return {"status": "roto"}


@app.get("/api/tasks", response_model=list[TaskOut])
def list_tasks(session: Session = Depends(get_session)):
    return session.scalars(select(Task).order_by(Task.id)).all()


@app.post("/api/tasks", response_model=TaskOut, status_code=201)
def create_task(data: TaskIn, session: Session = Depends(get_session)):
    task = Task(title=data.title.strip())
    session.add(task)
    session.commit()
    logger.info("Tarea creada", extra={"event": "task_created", "task_id": task.id})
    return task


@app.get("/api/tasks/{task_id}", response_model=TaskOut)
def get_task(task_id: int, session: Session = Depends(get_session)):
    return _get_or_404(session, task_id)


@app.put("/api/tasks/{task_id}", response_model=TaskOut)
def update_task(task_id: int, data: TaskUpdate, session: Session = Depends(get_session)):
    task = _get_or_404(session, task_id)
    if data.title is not None:
        task.title = data.title.strip()
    if data.done is not None:
        task.done = data.done
    session.commit()
    logger.info("Tarea actualizada", extra={"event": "task_updated", "task_id": task.id})
    return task


@app.delete("/api/tasks/{task_id}", status_code=204)
def delete_task(task_id: int, session: Session = Depends(get_session)):
    task = _get_or_404(session, task_id)
    session.delete(task)
    session.commit()
    logger.info("Tarea eliminada", extra={"event": "task_deleted", "task_id": task_id})
    return Response(status_code=204)
