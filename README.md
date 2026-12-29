# AC Infinity Prometheus Exporter

A Prometheus exporter for AC Infinity UIS controllers (grow tent fans and environmental equipment).

**[Documentation](https://lukeevanstech.github.io/acinfinity-exporter/)**

## Features

- Polls AC Infinity cloud API at configurable intervals
- Exposes metrics for Prometheus scraping
- Supports multiple controllers and devices
- Handles sensor data from AI controller probes (temperature, humidity, VPD, CO2, light, soil, hydro, water detect)
- Automatic re-authentication on token expiry
- **Fan Sync Controller**: Automatically sync intake fan speed to a percentage of exhaust fan speed

## Metrics

### Controller Metrics

| Metric                                      | Description                       | Labels                         |
| ------------------------------------------- | --------------------------------- | ------------------------------ |
| `acinfinity_controller_info`                | Controller information (always 1) | controller_id, controller_name |
| `acinfinity_controller_temperature_celsius` | Controller temperature in Celsius | controller_id, controller_name |
| `acinfinity_controller_humidity_percent`    | Controller humidity percentage    | controller_id, controller_name |
| `acinfinity_controller_vpd_kpa`             | Controller VPD in kPa             | controller_id, controller_name |

### Device Metrics

| Metric                     | Description                   | Labels                           |
| -------------------------- | ----------------------------- | -------------------------------- |
| `acinfinity_device_info`   | Device information (always 1) | controller_id, port, device_name |
| `acinfinity_device_speed`  | Device speed (0-10)           | controller_id, port, device_name |
| `acinfinity_device_online` | Device online status (1/0)    | controller_id, port, device_name |
| `acinfinity_device_state`  | Device state                  | controller_id, port, device_name |

### Sensor Metrics

| Metric                                              | Description                                  | Labels                           |
| --------------------------------------------------- | -------------------------------------------- | -------------------------------- |
| `acinfinity_sensor_temperature_celsius`             | Sensor temperature in Celsius                | controller_id, port, sensor_type |
| `acinfinity_sensor_humidity_percent`                | Sensor humidity percentage                   | controller_id, port, sensor_type |
| `acinfinity_sensor_vpd_kpa`                         | Sensor VPD in kPa                            | controller_id, port, sensor_type |
| `acinfinity_sensor_co2_ppm`                         | CO2 level in ppm                             | controller_id, port              |
| `acinfinity_sensor_light_percent`                   | Light level percentage                       | controller_id, port              |
| `acinfinity_sensor_soil_percent`                    | Soil moisture percentage                     | controller_id, port              |
| `acinfinity_sensor_hydro_ph`                        | Hydro sensor pH                              | controller_id, port              |
| `acinfinity_sensor_hydro_ec_microsiemens_per_cm`    | Hydro sensor conductivity in µS/cm           | controller_id, port              |
| `acinfinity_sensor_hydro_tds_ppm`                   | Hydro sensor total dissolved solids in ppm   | controller_id, port              |
| `acinfinity_sensor_hydro_water_temperature_celsius` | Hydro sensor water temperature in Celsius    | controller_id, port              |
| `acinfinity_sensor_water_detected`                  | Water detect sensor (1=water present, 0=dry) | controller_id, port              |

### Exporter Metrics

| Metric                             | Description                                 |
| ---------------------------------- | ------------------------------------------- |
| `acinfinity_last_scrape_success`   | Whether the last API scrape succeeded (1/0) |
| `acinfinity_last_scrape_timestamp` | Unix timestamp of last scrape               |

## Configuration

| Environment Variable  | Required | Default | Description                                 |
| --------------------- | -------- | ------- | ------------------------------------------- |
| `ACINFINITY_EMAIL`    | Yes      | -       | AC Infinity account email                   |
| `ACINFINITY_PASSWORD` | Yes      | -       | AC Infinity account password                |
| `METRICS_PORT`        | No       | 8000    | Port to expose metrics                      |
| `POLL_INTERVAL`       | No       | 60      | Seconds between API polls                   |
| `LOG_LEVEL`           | No       | INFO    | Logging level (DEBUG, INFO, WARNING, ERROR) |

## Usage

### Docker

```bash
docker run -d \
  --name acinfinity-exporter \
  -p 8000:8000 \
  -e ACINFINITY_EMAIL=your@email.com \
  -e ACINFINITY_PASSWORD=yourpassword \
  ghcr.io/lukeevanstech/acinfinity-exporter:1.1.7
```

### Docker Compose

```yaml
services:
  acinfinity-exporter:
    image: ghcr.io/lukeevanstech/acinfinity-exporter:1.1.7
    container_name: acinfinity-exporter
    restart: unless-stopped
    ports:
      - "8000:8000"
    environment:
      ACINFINITY_EMAIL: your@email.com
      ACINFINITY_PASSWORD: yourpassword
      POLL_INTERVAL: 60
      LOG_LEVEL: INFO
```

### Prometheus Configuration

```yaml
scrape_configs:
  - job_name: "acinfinity"
    static_configs:
      - targets: ["acinfinity-exporter:8000"]
    scrape_interval: 60s
```

## Endpoints

| Endpoint   | Description                 |
| ---------- | --------------------------- |
| `/metrics` | Prometheus metrics          |
| `/health`  | Health check (returns "OK") |

## Building

```bash
docker build -t acinfinity-exporter .
```

## Running the tests

The tests run offline: every API call is answered by a fake session, so they need no account, token or controller.

```bash
pip install -r requirements-dev.txt
python -m pytest
```

## Fan Sync Controller

The fan sync controller automatically keeps intake fan speed synchronized to a percentage of exhaust fan speed, creating a slight positive pressure bias.

### How It Works

1. Polls the AC Infinity API to read exhaust fan speed
2. Calculates target intake speed (default: 85% of exhaust)
3. Sets intake fan to ON mode with calculated speed
4. Repeats at configurable interval

### Fan Sync Configuration

| Environment Variable  | Required | Default | Description                                  |
| --------------------- | -------- | ------- | -------------------------------------------- |
| `ACINFINITY_EMAIL`    | Yes      | -       | AC Infinity account email                    |
| `ACINFINITY_PASSWORD` | Yes      | -       | AC Infinity account password                 |
| `EXHAUST_CONTROLLER`  | Yes      | -       | Name of exhaust controller (as shown in app) |
| `EXHAUST_PORT`        | No       | 1       | Port number of exhaust fan (1-4)             |
| `INTAKE_CONTROLLER`   | Yes      | -       | Name of intake controller (as shown in app)  |
| `INTAKE_PORT`         | No       | 1       | Port number of intake fan (1-4)              |
| `INTAKE_RATIO`        | No       | 0.85    | Intake speed ratio (0.85 = 85% of exhaust)   |
| `SYNC_INTERVAL`       | No       | 60      | Seconds between sync checks                  |
| `LOG_LEVEL`           | No       | INFO    | Logging level                                |

The intake and the exhaust must be different fans. If both are on one controller, set at least one of the two ports; fan sync does not start when both settings name the same port.

### Running Fan Sync

```bash
docker run -d \
  --entrypoint python --no-healthcheck \
  --name acinfinity-fan-sync \
  -e ACINFINITY_EMAIL=your@email.com \
  -e ACINFINITY_PASSWORD=yourpassword \
  -e EXHAUST_CONTROLLER="Garage Main Rack" \
  -e INTAKE_CONTROLLER="Garage Comms Rack" \
  -e INTAKE_RATIO=0.85 \
  ghcr.io/lukeevanstech/acinfinity-exporter:1.1.7 \
  -m src.fan_sync
```

### Kubernetes Deployment

See `deploy/kubernetes/` for Flux CD / Helm manifests to deploy in a Kubernetes cluster.

## License

MIT
