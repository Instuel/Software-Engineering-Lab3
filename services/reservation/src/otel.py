"""NekoCafé Reservation Service - OpenTelemetry 初始化"""

import os
import logging

from opentelemetry import trace, metrics
from opentelemetry.sdk.trace import TracerProvider
from opentelemetry.sdk.trace.export import BatchSpanProcessor
from opentelemetry.sdk.metrics import MeterProvider
from opentelemetry.sdk.metrics.export import PeriodicExportingMetricReader
from opentelemetry.sdk.resources import Resource, SERVICE_NAME, SERVICE_VERSION, DEPLOYMENT_ENVIRONMENT
from opentelemetry.exporter.otlp.proto.grpc.trace_exporter import OTLPSpanExporter
from opentelemetry.exporter.otlp.proto.grpc.metric_exporter import OTLPMetricExporter
from opentelemetry.instrumentation.fastapi import FastAPIInstrumentor
from opentelemetry.instrumentation.logging import LoggingInstrumentor

logger = logging.getLogger("reservation.otel")


def setup_telemetry(app) -> None:
    """初始化 OpenTelemetry 三类信号：Traces / Metrics / Logs"""

    service_name = "nekocafe-reservation"
    env = os.environ.get("DEPLOYMENT_ENV", "dev")
    otlp_endpoint = os.environ.get("OTEL_EXPORTER_OTLP_ENDPOINT", "http://otel-collector:4317")

    resource = Resource.create({
        SERVICE_NAME: service_name,
        SERVICE_VERSION: os.environ.get("APP_VERSION", "0.1.0"),
        DEPLOYMENT_ENVIRONMENT: env,
    })

    # ── 1. Tracing ──────────────────────────────────────────
    trace_provider = TracerProvider(resource=resource)

    # 采样策略：开发环境 AlwaysOn，生产环境 ParentBased + TraceIdRatio
    sample_rate = float(os.environ.get("OTEL_TRACES_SAMPLING_RATE", "1.0"))
    if env == "prod":
        from opentelemetry.sdk.trace.sampling import ParentBasedTraceIdRatio
        trace_provider.sampler = ParentBasedTraceIdRatio(rate=sample_rate)
    # 默认 AlwaysOn

    span_exporter = OTLPSpanExporter(endpoint=otlp_endpoint, insecure=True)
    trace_provider.add_span_processor(BatchSpanProcessor(span_exporter))
    trace.set_tracer_provider(trace_provider)

    # ── 2. Metrics ──────────────────────────────────────────
    metric_reader = PeriodicExportingMetricReader(
        OTLPMetricExporter(endpoint=otlp_endpoint, insecure=True),
        export_interval_millis=15000,
    )
    meter_provider = MeterProvider(resource=resource, metric_readers=[metric_reader])
    metrics.set_meter_provider(meter_provider)

    # ── 3. Logging（自动注入 trace_id / span_id） ──────────
    LoggingInstrumentor().instrument(set_logging_format=True)

    # ── 4. FastAPI 自动埋点 ─────────────────────────────────
    FastAPIInstrumentor.instrument_app(app)

    logger.info(
        f"OpenTelemetry initialized: service={service_name}, "
        f"env={env}, endpoint={otlp_endpoint}, sample_rate={sample_rate}"
    )
