"""Tests for the mapping from API payloads to Prometheus gauges."""

import pytest
from prometheus_client import REGISTRY, Gauge
from src import metrics
from src.collector import ACInfinityCollector, scale_value


class StubClient:  # pylint: disable=too-few-public-methods
    """Returns each payload in turn."""

    def __init__(self, *payloads):
        self.payloads = list(payloads)

    def get_devices(self):
        """Return the next payload, or raise it."""
        payload = self.payloads.pop(0)
        if isinstance(payload, Exception):
            raise payload
        return payload


@pytest.fixture(autouse=True)
def clean_gauges():
    """The gauges are module globals, so empty them between tests."""
    for gauge in vars(metrics).values():
        if isinstance(gauge, Gauge):
            gauge.clear()
    metrics.last_scrape_success.set(-1)


def controller(ports=None, sensors=None, name="Tent", **extra):
    """Build one entry of the devInfoListAll response."""
    info = {"ports": ports, "sensors": sensors, **extra}
    return {"devId": "c1", "devName": name, "deviceInfo": info}


def sample(name, **labels):
    """Read one exported value; None when the series does not exist."""
    return REGISTRY.get_sample_value(f"acinfinity_{name}", labels)


def collect(*payloads):
    """Run one collection per payload."""
    collector = ACInfinityCollector(StubClient(*payloads))
    for _ in payloads:
        collector.collect()


def test_controller_readings_are_scaled_from_hundredths():
    """The API reports hundredths of a unit."""
    collect([controller(temperature=2345, humidity=5510, vpdnums=128, curMode=3)])

    labels = {"controller_id": "c1", "controller_name": "Tent"}
    assert sample("controller_temperature_celsius", **labels) == 23.45
    assert sample("controller_humidity_percent", **labels) == 55.1
    assert sample("controller_vpd_kpa", **labels) == 1.28
    assert sample("controller_mode", **labels) == 3
    assert sample("last_scrape_success") == 1


def test_missing_readings_are_not_exported_as_zero():
    """A standalone fan reports no temperature and null ports."""
    collect([controller()])

    labels = {"controller_id": "c1", "controller_name": "Tent"}
    assert sample("controller_info", **labels) == 1
    assert sample("controller_temperature_celsius", **labels) is None


@pytest.mark.parametrize("resistance, connected", [(65535, 0), (0, 1), (3300, 1)])
def test_port_metrics(resistance, connected):
    """65535 is the API's marker for an empty port."""
    port = {
        "port": 2,
        "portName": "Exhaust",
        "speak": 7,
        "online": 1,
        "portResistance": resistance,
    }
    collect([controller(ports=[port])])

    labels = {"controller_id": "c1", "port": "2", "device_name": "Exhaust"}
    assert sample("device_speed", **labels) == 7
    assert sample("device_online", **labels) == 1
    assert sample("device_connected", **labels) == connected


@pytest.mark.parametrize(
    "value, precision, expected", [(2345, 3, 23.45), (71, 2, 7.1), (640, 1, 640.0)]
)
def test_scale_value(value, precision, expected):
    """Precision is one more than the number of decimal places."""
    assert scale_value(value, precision) == expected


@pytest.mark.parametrize(
    "sensor, metric, sensor_type, expected",
    [
        # 77.00 F with no unit given: the type id says Fahrenheit.
        ((0, 7700, 3, None), "temperature_celsius", "probe_temp", 25.0),
        # The unit wins over the type id, in both directions.
        ((0, 2500, 3, 1), "temperature_celsius", "probe_temp", 25.0),
        ((5, 7700, 3, 0), "temperature_celsius", "ctrl_temp", 25.0),
        ((2, 6012, 3, None), "humidity_percent", "probe_humidity", 60.12),
        ((7, 115, 3, None), "vpd_kpa", "ctrl_vpd", 1.15),
        ((11, 812, 1, None), "co2_ppm", None, 812),
        ((13, 61, 2, None), "hydro_ph", None, 6.1),
        # mS/cm and ppt are exported in the smaller unit.
        ((14, 1400, 1, None), "hydro_ec_microsiemens_per_cm", None, 1400),
        ((15, 14, 2, None), "hydro_ec_microsiemens_per_cm", None, 1400),
        ((17, 7, 2, None), "hydro_tds_ppm", None, 700),
        ((18, 6800, 3, None), "hydro_water_temperature_celsius", None, 20.0),
        ((20, 1, 1, None), "water_detected", None, 1),
    ],
)
def test_sensor_mapping(sensor, metric, sensor_type, expected):
    """Each sensor type lands on its own gauge in its documented unit."""
    kind, value, precision, unit = sensor
    raw = {
        "sensorType": kind,
        "sensorData": value,
        "sensorPrecision": precision,
        "sensorUnit": unit,
        "accessPort": 1,
    }
    collect([controller(sensors=[raw])])

    labels = {"controller_id": "c1", "port": "1"}
    if sensor_type:
        labels["sensor_type"] = sensor_type
    assert sample(f"sensor_{metric}", **labels) == pytest.approx(expected)


def test_unknown_and_empty_sensors_are_skipped():
    """A sensor the exporter does not know must not stop the ones it does."""
    collect(
        [
            controller(
                sensors=[
                    {"sensorType": 99, "sensorData": 1},
                    {"sensorType": 11, "sensorData": None},
                    {"sensorType": 12, "sensorData": 40, "accessPort": 3},
                ]
            )
        ]
    )

    assert sample("sensor_light_percent", controller_id="c1", port="3") == 40
    assert sample("sensor_co2_ppm", controller_id="c1", port="0") is None


def test_series_for_a_renamed_controller_and_removed_port_are_dropped():
    """Old label sets must not linger next to the new ones."""
    collect(
        [controller(ports=[{"port": 1, "portName": "Fan", "speak": 5}], humidity=1)],
        [controller(name="Shed", humidity=1)],
    )

    assert sample("device_speed", controller_id="c1", port="1", device_name="Fan") is (
        None
    )
    names = {"controller_id": "c1", "controller_name": "Tent"}
    assert sample("controller_humidity_percent", **names) is None
    names["controller_name"] = "Shed"
    assert sample("controller_humidity_percent", **names) == 0.01


def test_an_empty_answer_marks_the_scrape_as_failed():
    """No devices means the client failed."""
    collect([controller()], [])

    assert sample("last_scrape_success") == 0


def test_a_payload_that_cannot_be_read_fails_the_scrape_but_not_the_exporter():
    """The polling thread must outlive a bad payload and say that it failed."""
    good = [controller(humidity=5000)]
    collector = ACInfinityCollector(StubClient(good, [None], TypeError("bad"), good))

    results = []
    for _ in range(4):
        collector.collect()
        results.append(sample("last_scrape_success"))

    assert results == [1, 0, 0, 1]


def test_a_firmware_update_replaces_the_version_series():
    """Two version series per controller would break joins on controller_id."""
    old, new = controller(), controller()
    old["firmwareVersion"], new["firmwareVersion"] = "1.0", "1.1"
    collect([old], [new])

    labels = {
        "controller_id": "c1",
        "controller_name": "Tent",
        "hardware_version": "unknown",
        "wifi_name": "unknown",
    }
    assert sample("controller_version_info", firmware_version="1.1", **labels) == 1
    assert sample("controller_version_info", firmware_version="1.0", **labels) is None


def test_a_bad_controller_does_not_hide_the_others_or_leave_old_series():
    """One unreadable entry fails the scrape, but the rest is still collected."""
    bad = {"devId": "c0", "devName": "Bad", "deviceInfo": None}
    old, new = controller(humidity=5000), controller(humidity=6000)
    old["firmwareVersion"], new["firmwareVersion"] = "1.0", "1.1"
    collect([old], [bad, new])

    labels = {"controller_id": "c1", "controller_name": "Tent"}
    assert sample("controller_humidity_percent", **labels) == 60
    assert sample("last_scrape_success") == 0
    labels |= {"hardware_version": "unknown", "wifi_name": "unknown"}
    assert sample("controller_version_info", firmware_version="1.0", **labels) is None


def test_a_reading_that_disappears_is_dropped_until_it_returns():
    """The last value must not stay on the endpoint as if it were current."""

    def payload(info, port):
        port = {"port": 1, "portName": "Fan", **port}
        return [controller(ports=[port], **info)]

    readings = {
        "controller_temperature_celsius": ("temperature", 2345, 23.45),
        "controller_humidity_percent": ("humidity", 5510, 55.1),
        "controller_vpd_kpa": ("vpdnums", 128, 1.28),
        "controller_temperature_trend": ("tTrend", 1, 1),
        "controller_humidity_trend": ("hTrend", 2, 2),
        "controller_mode": ("curMode", 3, 3),
    }
    port_readings = {
        "device_speed": ("speak", 7, 7),
        "device_online": ("online", 1, 1),
        "device_state": ("state", 1, 1),
        "device_mode": ("curMode", 2, 2),
        "device_connected": ("portResistance", 3300, 1),
        "device_overcurrent": ("overcurrentStatus", 1, 1),
        "device_abnormal": ("abnormalState", 4, 4),
    }
    labels = {"controller_id": "c1", "controller_name": "Tent"}
    port_labels = {"controller_id": "c1", "port": "1", "device_name": "Fan"}
    info = {field: raw for field, raw, _ in readings.values()}
    port = {field: raw for field, raw, _ in port_readings.values()}
    full = payload(info, port)
    collector = ACInfinityCollector(
        StubClient(full, payload({"humidity": 0}, {"speak": 0}), full)
    )

    def exported():
        return {
            **{name: sample(name, **labels) for name in readings},
            **{name: sample(name, **port_labels) for name in port_readings},
        }

    expected = {name: r[2] for name, r in (readings | port_readings).items()}
    collector.collect()
    assert exported() == expected

    # Zero is a reading. Everything else was left out of this answer.
    collector.collect()
    assert exported() == {
        **dict.fromkeys(expected),
        "controller_humidity_percent": 0,
        "device_speed": 0,
    }
    assert sample("controller_info", **labels) == 1
    assert sample("last_scrape_success") == 1

    collector.collect()
    assert exported() == expected
