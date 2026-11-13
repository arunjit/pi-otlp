# PiOTLP End-to-End Python + rqlite Example

A minimal containerized Python app managed with [`uv`](https://docs.astral.sh/uv/) that demonstrates **multi-network isolation** alongside **OTLP metrics, logs, and traces**:

- **`rqlite`** sits on a private `example-internal-net` (unreachable by `pi-otlp` or other apps).
- **`example-app`** attaches to both `example-internal-net` (to read/write `http://rqlite:4001`) and `pi-otlp-net` (to send OTLP telemetry to `http://otel-collector:4317`).

## Run Locally

1. **Start `pi-otlp` with the `full` profile** (from the repository root):
   ```bash
   podman compose --env-file profiles/big_pi.env up -d
   ```

2. **Start this example app + rqlite** (from `example/`):
   ```bash
   cd example
   podman compose up --build
   ```
   *(Works identically with `docker compose` if you use Docker).*

3. **Verify all three signals in Grafana (`http://localhost:3000` $\to$ Explore):**
   - **VictoriaMetrics:** Query `demo_requests_total`, `demo_db_operations_total`, or `demo_request_duration_ms_bucket`
   - **VictoriaLogs:** Query `*` or `pi-otlp-example` (shows `rqlite rows=... avg=...` with correlated `trace_id`)
   - **VictoriaTraces:** Search for service `pi-otlp-example` to inspect `handle_sensor_ping` $\to$ `rqlite.write` & `rqlite.read` spans

4. **Clean up (tear down consumer before `pi-otlp`):**
   ```bash
   cd example && podman compose down
   cd .. && podman compose --env-file profiles/big_pi.env down
   ```
