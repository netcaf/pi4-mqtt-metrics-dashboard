#!/usr/bin/env python3
"""Publish live Raspberry Pi system metrics to an MQTT broker.

Reads real hardware/OS metrics (no external sensor required) and
publishes each one to its own MQTT topic every POLL_INTERVAL seconds:

  pi4/metrics/cpu_temp        (float, deg C)
  pi4/metrics/cpu_load        (float, 1-minute load average)
  pi4/metrics/memory_percent  (float, % used)
  pi4/metrics/disk_percent    (float, % used on /)
  pi4/metrics/all             (JSON object with all of the above + timestamp)

Configuration is via environment variables so it can run unchanged
in a systemd unit or a plain shell:

  MQTT_HOST          default "localhost"
  MQTT_PORT          default 1883
  MQTT_TOPIC_PREFIX  default "pi4/metrics"
  POLL_INTERVAL       default 5 (seconds)
"""
import json
import os
import time
from pathlib import Path

import psutil
import paho.mqtt.client as mqtt

MQTT_HOST = os.environ.get("MQTT_HOST", "localhost")
MQTT_PORT = int(os.environ.get("MQTT_PORT", "1883"))
TOPIC_PREFIX = os.environ.get("MQTT_TOPIC_PREFIX", "pi4/metrics")
POLL_INTERVAL = float(os.environ.get("POLL_INTERVAL", "5"))

THERMAL_ZONE = Path("/sys/class/thermal/thermal_zone0/temp")


def read_cpu_temp_celsius() -> float:
    """Read the SoC temperature straight from the kernel thermal zone."""
    raw = THERMAL_ZONE.read_text().strip()
    return round(int(raw) / 1000, 1)


def read_metrics() -> dict:
    return {
        "cpu_temp": read_cpu_temp_celsius(),
        "cpu_load": round(os.getloadavg()[0], 2),
        "memory_percent": psutil.virtual_memory().percent,
        "disk_percent": psutil.disk_usage("/").percent,
        "timestamp": int(time.time()),
    }


def main() -> None:
    client = mqtt.Client(client_id="pi4-metrics-publisher")
    client.connect(MQTT_HOST, MQTT_PORT, keepalive=60)
    client.loop_start()

    print(f"Publishing metrics to {MQTT_HOST}:{MQTT_PORT} under '{TOPIC_PREFIX}/*' every {POLL_INTERVAL}s")
    try:
        while True:
            metrics = read_metrics()
            for key in ("cpu_temp", "cpu_load", "memory_percent", "disk_percent"):
                client.publish(f"{TOPIC_PREFIX}/{key}", metrics[key], qos=0, retain=True)
            client.publish(f"{TOPIC_PREFIX}/all", json.dumps(metrics), qos=0, retain=True)
            time.sleep(POLL_INTERVAL)
    except KeyboardInterrupt:
        pass
    finally:
        client.loop_stop()
        client.disconnect()


if __name__ == "__main__":
    main()
