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

from .auth import create_token, get_current_user, hash_password, verify_password
from .db import Task, User, engine, get_session, init_db
from .telemetry import setup_logging, setup_telemetry

setup_logging()
logger = logging.getLogger("app")


@asynccontextmanager
async def lifespan(_: FastAPI):
    init_db()
    logger.info("Aplicación iniciada", extra={"event": "startup"})
    yield
    logger.info("Aplicación detenida", extra={"event": "shutdown"})


app = FastAPI(title="Gestor de Tareas", version="2.0.0", lifespan=lifespan)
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


EMAIL_PATTERN = r"^[^@\s]+@[^@\s]+\.[^@\s]+$"


class UserCreate(BaseModel):
    nombre: str = Field(min_length=2, max_length=100)
    email: str = Field(max_length=150, pattern=EMAIL_PATTERN)
    password: str = Field(min_length=6, max_length=128)


class UserUpdate(BaseModel):
    nombre: str | None = Field(default=None, min_length=2, max_length=100)
    email: str | None = Field(default=None, max_length=150, pattern=EMAIL_PATTERN)
    password: str | None = Field(default=None, min_length=6, max_length=128)


class UserOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    id: int
    nombre: str
    email: str
    created_at: datetime


class LoginIn(BaseModel):
    email: str = Field(max_length=150)
    password: str = Field(min_length=1, max_length=128)


class TokenOut(BaseModel):
    access_token: str
    token_type: str = "bearer"
    user: UserOut


def _get_or_404(session: Session, task_id: int) -> Task:
    task = session.get(Task, task_id)
    if task is None:
        raise HTTPException(status_code=404, detail="Tarea no encontrada")
    return task


def _user_or_404(session: Session, user_id: int) -> User:
    user = session.get(User, user_id)
    if user is None:
        raise HTTPException(status_code=404, detail="Usuario no encontrado")
    return user


def _email_taken(session: Session, email: str, exclude_id: int | None = None) -> bool:
    query = select(User).where(User.email == email)
    if exclude_id is not None:
        query = query.where(User.id != exclude_id)
    return session.scalars(query).first() is not None


def _create_user(session: Session, data: UserCreate) -> User:
    email = data.email.strip().lower()
    if _email_taken(session, email):
        raise HTTPException(status_code=409, detail="El correo ya está registrado")
    user = User(nombre=data.nombre.strip(), email=email, password_hash=hash_password(data.password))
    session.add(user)
    session.commit()
    return user


# ---- Endpoints ----
@app.get("/api/health")
def health(session: Session = Depends(get_session)):
    session.execute(text("SELECT 1"))
    return {"status": "ok"}


# ---- Autenticación: registro, login y usuario actual ----
@app.post("/api/auth/register", response_model=UserOut, status_code=201)
def register(data: UserCreate, session: Session = Depends(get_session)):
    user = _create_user(session, data)
    logger.info("Usuario registrado", extra={"event": "user_registered", "user_id": user.id})
    return user


@app.post("/api/auth/login", response_model=TokenOut)
def login(data: LoginIn, session: Session = Depends(get_session)):
    email = data.email.strip().lower()
    user = session.scalars(select(User).where(User.email == email)).first()
    if user is None or not verify_password(data.password, user.password_hash):
        logger.warning("Login fallido", extra={"event": "login_failed"})
        raise HTTPException(status_code=401, detail="Correo o contraseña incorrectos")
    logger.info("Login correcto", extra={"event": "login_ok", "user_id": user.id})
    return TokenOut(access_token=create_token(user), user=UserOut.model_validate(user))


@app.get("/api/auth/me", response_model=UserOut)
def me(current: User = Depends(get_current_user)):
    return current


# ---- CRUD de usuarios (requiere sesión iniciada) ----
@app.get("/api/users", response_model=list[UserOut])
def list_users(session: Session = Depends(get_session), _: User = Depends(get_current_user)):
    return session.scalars(select(User).order_by(User.id)).all()


@app.post("/api/users", response_model=UserOut, status_code=201)
def create_user(
    data: UserCreate,
    session: Session = Depends(get_session),
    _: User = Depends(get_current_user),
):
    user = _create_user(session, data)
    logger.info("Usuario creado", extra={"event": "user_created", "user_id": user.id})
    return user


@app.get("/api/users/{user_id}", response_model=UserOut)
def get_user(
    user_id: int,
    session: Session = Depends(get_session),
    _: User = Depends(get_current_user),
):
    return _user_or_404(session, user_id)


@app.put("/api/users/{user_id}", response_model=UserOut)
def update_user(
    user_id: int,
    data: UserUpdate,
    session: Session = Depends(get_session),
    _: User = Depends(get_current_user),
):
    user = _user_or_404(session, user_id)
    if data.email is not None:
        email = data.email.strip().lower()
        if _email_taken(session, email, exclude_id=user_id):
            raise HTTPException(status_code=409, detail="El correo ya está registrado")
        user.email = email
    if data.nombre is not None:
        user.nombre = data.nombre.strip()
    if data.password:
        user.password_hash = hash_password(data.password)
    session.commit()
    logger.info("Usuario actualizado", extra={"event": "user_updated", "user_id": user.id})
    return user


@app.delete("/api/users/{user_id}", status_code=204)
def delete_user(
    user_id: int,
    session: Session = Depends(get_session),
    current: User = Depends(get_current_user),
):
    if user_id == current.id:
        raise HTTPException(status_code=400, detail="No puedes eliminar tu propio usuario")
    user = _user_or_404(session, user_id)
    session.delete(user)
    session.commit()
    logger.info("Usuario eliminado", extra={"event": "user_deleted", "user_id": user_id})
    return Response(status_code=204)


# ---- CRUD de tareas (requiere sesión iniciada) ----
@app.get("/api/tasks", response_model=list[TaskOut])
def list_tasks(session: Session = Depends(get_session), _: User = Depends(get_current_user)):
    return session.scalars(select(Task).order_by(Task.id)).all()


@app.post("/api/tasks", response_model=TaskOut, status_code=201)
def create_task(
    data: TaskIn, session: Session = Depends(get_session), _: User = Depends(get_current_user)
):
    task = Task(title=data.title.strip())
    session.add(task)
    session.commit()
    logger.info("Tarea creada", extra={"event": "task_created", "task_id": task.id})
    return task


@app.get("/api/tasks/{task_id}", response_model=TaskOut)
def get_task(
    task_id: int, session: Session = Depends(get_session), _: User = Depends(get_current_user)
):
    return _get_or_404(session, task_id)


@app.put("/api/tasks/{task_id}", response_model=TaskOut)
def update_task(
    task_id: int,
    data: TaskUpdate,
    session: Session = Depends(get_session),
    _: User = Depends(get_current_user),
):
    task = _get_or_404(session, task_id)
    if data.title is not None:
        task.title = data.title.strip()
    if data.done is not None:
        task.done = data.done
    session.commit()
    logger.info("Tarea actualizada", extra={"event": "task_updated", "task_id": task.id})
    return task


@app.delete("/api/tasks/{task_id}", status_code=204)
def delete_task(
    task_id: int, session: Session = Depends(get_session), _: User = Depends(get_current_user)
):
    task = _get_or_404(session, task_id)
    session.delete(task)
    session.commit()
    logger.info("Tarea eliminada", extra={"event": "task_deleted", "task_id": task_id})
    return Response(status_code=204)
