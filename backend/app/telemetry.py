"""Instrumentación OpenTelemetry (OTLP/HTTP) hacia OpenObserve: trazas, métricas y logs."""
import base64
import logging
import os

from opentelemetry import metrics, trace
from opentelemetry._logs import set_logger_provider
from opentelemetry.exporter.otlp.proto.http._log_exporter import OTLPLogExporter
from opentelemetry.exporter.otlp.proto.http.metric_exporter import OTLPMetricExporter
from opentelemetry.exporter.otlp.proto.http.trace_exporter import OTLPSpanExporter
from opentelemetry.instrumentation.fastapi import FastAPIInstrumentor
from opentelemetry.instrumentation.sqlalchemy import SQLAlchemyInstrumentor
from opentelemetry.sdk._logs import LoggerProvider, LoggingHandler
from opentelemetry.sdk._logs.export import BatchLogRecordProcessor
from opentelemetry.sdk.metrics import MeterProvider
from opentelemetry.sdk.metrics.export import PeriodicExportingMetricReader
from opentelemetry.sdk.resources import Resource
from opentelemetry.sdk.trace import TracerProvider
from opentelemetry.sdk.trace.export import BatchSpanProcessor

SERVICE_NAME = os.getenv("SERVICE_NAME", "tareas-backend")


def _enabled() -> bool:
    return os.getenv("OTEL_ENABLED", "false").lower() in ("1", "true", "yes")


def setup_logging() -> None:
    logging.basicConfig(
        level=logging.INFO,
        format="%(asctime)s %(levelname)s %(name)s %(message)s",
    )


def setup_telemetry(app, engine) -> None:
    """Configura los exportadores OTLP. Si OTEL_ENABLED=false, solo deja la API no-op."""
    log = logging.getLogger("app.telemetry")
    if not _enabled():
        log.info("OpenTelemetry deshabilitado (OTEL_ENABLED=false)")
        return

    endpoint = os.getenv("O2_OTLP_ENDPOINT", "http://openobserve:5080/api/default").rstrip("/")
    user = os.getenv("O2_USER", "")
    password = os.getenv("O2_PASSWORD", "")
    token = base64.b64encode(f"{user}:{password}".encode()).decode()
    headers = {"Authorization": f"Basic {token}", "stream-name": "default"}

    resource = Resource.create(
        {
            "service.name": SERVICE_NAME,
            "service.version": os.getenv("APP_VERSION", "dev"),
            "deployment.environment": os.getenv("APP_ENV", "produccion"),
        }
    )

    # Trazas
    tracer_provider = TracerProvider(resource=resource)
    tracer_provider.add_span_processor(
        BatchSpanProcessor(OTLPSpanExporter(endpoint=f"{endpoint}/v1/traces", headers=headers))
    )
    trace.set_tracer_provider(tracer_provider)

    # Métricas
    reader = PeriodicExportingMetricReader(
        OTLPMetricExporter(endpoint=f"{endpoint}/v1/metrics", headers=headers),
        export_interval_millis=15000,
    )
    metrics.set_meter_provider(MeterProvider(resource=resource, metric_readers=[reader]))

    # Logs
    logger_provider = LoggerProvider(resource=resource)
    logger_provider.add_log_record_processor(
        BatchLogRecordProcessor(OTLPLogExporter(endpoint=f"{endpoint}/v1/logs", headers=headers))
    )
    set_logger_provider(logger_provider)
    logging.getLogger().addHandler(LoggingHandler(level=logging.INFO, logger_provider=logger_provider))

    # Auto-instrumentación: spans por petición HTTP y por consulta SQL
    FastAPIInstrumentor.instrument_app(app, excluded_urls="api/health")
    SQLAlchemyInstrumentor().instrument(engine=engine)

    log.info("OpenTelemetry habilitado -> %s", endpoint)
