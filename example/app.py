import json
import logging
import os
import random
import signal
import sys
import time
import urllib.error
import urllib.request

from opentelemetry import metrics, trace
from opentelemetry._logs import set_logger_provider
from opentelemetry.exporter.otlp.proto.grpc._log_exporter import OTLPLogExporter
from opentelemetry.exporter.otlp.proto.grpc.metric_exporter import OTLPMetricExporter
from opentelemetry.exporter.otlp.proto.grpc.trace_exporter import OTLPSpanExporter
from opentelemetry.sdk._logs import LoggerProvider, LoggingHandler
from opentelemetry.sdk._logs.export import BatchLogRecordProcessor
from opentelemetry.sdk.metrics import MeterProvider
from opentelemetry.sdk.metrics.export import PeriodicExportingMetricReader
from opentelemetry.sdk.resources import Resource
from opentelemetry.sdk.trace import TracerProvider
from opentelemetry.sdk.trace.export import BatchSpanProcessor

running = True


def _handle_signal(_signum: int, _frame: object) -> None:
    global running
    running = False


def init_telemetry() -> tuple[TracerProvider, MeterProvider, LoggerProvider]:
    """Initialize OTLP gRPC providers for traces, metrics, and logs."""
    resource = Resource.create(
        {
            "service.name": os.getenv("OTEL_SERVICE_NAME", "pi-otlp-example"),
            "service.version": "0.1.0",
        }
    )

    tracer_provider = TracerProvider(resource=resource)
    tracer_provider.add_span_processor(BatchSpanProcessor(OTLPSpanExporter()))
    trace.set_tracer_provider(tracer_provider)

    metric_reader = PeriodicExportingMetricReader(
        OTLPMetricExporter(), export_interval_millis=5000
    )
    meter_provider = MeterProvider(resource=resource, metric_readers=[metric_reader])
    metrics.set_meter_provider(meter_provider)

    logger_provider = LoggerProvider(resource=resource)
    logger_provider.add_log_record_processor(BatchLogRecordProcessor(OTLPLogExporter()))
    set_logger_provider(logger_provider)

    otel_handler = LoggingHandler(level=logging.INFO, logger_provider=logger_provider)
    stdout_handler = logging.StreamHandler(sys.stdout)
    stdout_handler.setFormatter(
        logging.Formatter("%(asctime)s [%(levelname)s] %(message)s")
    )

    root_logger = logging.getLogger()
    root_logger.setLevel(logging.INFO)
    root_logger.addHandler(otel_handler)
    root_logger.addHandler(stdout_handler)

    return tracer_provider, meter_provider, logger_provider


def rqlite_post(base_url: str, path: str, statements: list[list[object]]) -> dict:
    """Execute a statement or query against rqlite's HTTP JSON API."""
    req = urllib.request.Request(
        f"{base_url}{path}",
        data=json.dumps(statements).encode("utf-8"),
        headers={"Content-Type": "application/json"},
        method="POST",
    )
    with urllib.request.urlopen(req, timeout=5.0) as resp:
        return json.loads(resp.read().decode("utf-8"))


def wait_for_rqlite(base_url: str, logger: logging.Logger) -> None:
    """Wait until rqlite is ready and ensure the pings table exists."""
    while running:
        try:
            with urllib.request.urlopen(f"{base_url}/readyz", timeout=2.0) as resp:
                if resp.status == 200:
                    rqlite_post(
                        base_url,
                        "/db/execute",
                        [
                            [
                                "CREATE TABLE IF NOT EXISTS pings "
                                "(seq INTEGER PRIMARY KEY, status TEXT, latency_ms REAL)"
                            ]
                        ],
                    )
                    logger.info("Connected to rqlite at %s", base_url)
                    return
        except (urllib.error.URLError, TimeoutError):
            logger.info("Waiting for rqlite at %s...", base_url)
            time.sleep(1.0)


def main() -> None:
    signal.signal(signal.SIGINT, _handle_signal)
    signal.signal(signal.SIGTERM, _handle_signal)

    tracer_provider, meter_provider, logger_provider = init_telemetry()
    tracer = trace.get_tracer(__name__)
    meter = metrics.get_meter(__name__)
    logger = logging.getLogger("pi-otlp-example")

    req_counter = meter.create_counter(
        name="demo_requests_total",
        description="Total synthetic requests processed",
    )
    db_counter = meter.create_counter(
        name="demo_db_operations_total",
        description="Total rqlite database operations",
    )
    latency_hist = meter.create_histogram(
        name="demo_request_duration_ms",
        unit="ms",
        description="Synthetic request duration in milliseconds",
    )

    rqlite_url = os.getenv("RQLITE_URL", "http://rqlite:4001")
    interval = float(os.getenv("INTERVAL_SECONDS", "2.0"))
    wait_for_rqlite(rqlite_url, logger)

    seq = 0
    logger.info(
        "Started pi-otlp-example (OTLP=%s, rqlite=%s)",
        os.getenv("OTEL_EXPORTER_OTLP_ENDPOINT", "default"),
        rqlite_url,
    )

    while running:
        seq += 1
        with tracer.start_as_current_span("handle_sensor_ping") as parent_span:
            parent_span.set_attribute("ping.seq", seq)
            work_ms = random.uniform(12.0, 65.0)
            time.sleep(work_ms / 1000.0)
            status = "error" if seq % 10 == 0 else "ok"

            with tracer.start_as_current_span("rqlite.write") as write_span:
                write_span.set_attribute("db.system", "rqlite")
                write_span.set_attribute("db.operation", "INSERT")
                rqlite_post(
                    rqlite_url,
                    "/db/execute",
                    [
                        [
                            "INSERT OR REPLACE INTO pings (seq, status, latency_ms) VALUES (?, ?, ?)",
                            seq,
                            status,
                            work_ms,
                        ]
                    ],
                )
                db_counter.add(1, {"op": "write"})

            with tracer.start_as_current_span("rqlite.read") as read_span:
                read_span.set_attribute("db.system", "rqlite")
                read_span.set_attribute("db.operation", "SELECT")
                res = rqlite_post(
                    rqlite_url,
                    "/db/query",
                    [["SELECT COUNT(*), AVG(latency_ms) FROM pings"]],
                )
                row = res["results"][0]["values"][0]
                total_rows, avg_ms = row[0], row[1]
                read_span.set_attribute("db.row_count", total_rows)
                db_counter.add(1, {"op": "read"})

            req_counter.add(1, {"status": status})
            latency_hist.record(work_ms, {"status": status})

            if status == "error":
                logger.warning(
                    "Ping seq=%d status=error (%.1f ms) | rqlite rows=%d avg=%.1f ms",
                    seq,
                    work_ms,
                    total_rows,
                    avg_ms,
                )
            else:
                logger.info(
                    "Ping seq=%d status=ok (%.1f ms) | rqlite rows=%d avg=%.1f ms",
                    seq,
                    work_ms,
                    total_rows,
                    avg_ms,
                )

        time.sleep(interval)

    logger.info("Shutting down telemetry providers...")
    tracer_provider.shutdown()
    meter_provider.shutdown()
    logger_provider.shutdown()


if __name__ == "__main__":
    main()
