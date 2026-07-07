# Pi4 MQTT Metrics Dashboard

A small, self-contained MQTT project built on a single Raspberry Pi 4 running
Arch Linux ARM. It publishes **real, live hardware metrics** (CPU
temperature, load average, memory and disk usage) from the Pi over MQTT and
renders them on a web dashboard — no extra sensors, microcontrollers, or
cloud services required.

It was built as a hands-on introduction to the MQTT protocol: topics,
publish/subscribe, retained messages, and a broker/producer/consumer
architecture, using only hardware already at hand (the Pi itself and a
phone).

## Why no ESP32 / external sensors?

MQTT only requires a **broker** and at least two **clients** (a publisher and
a subscriber). A microcontroller like an ESP32 is a common way to get a
publisher, but it isn't a requirement of the protocol. Here, the Raspberry Pi
plays every role at once:

- **Broker** — Mosquitto running on the Pi
- **Publisher** — a Python script reading the Pi's own SoC thermal zone,
  load average, memory, and disk usage
- **Subscribers** — Node-RED (for the dashboard) and, optionally, any MQTT
  app on a phone

This keeps the project buildable with zero purchases, while staying
architecturally identical to a "real" IoT setup — a physical sensor (e.g. a
BME280) can be dropped in later by only changing the publisher script; the
broker, dashboard, and everything downstream stays the same.

## Architecture

```mermaid
flowchart LR
    subgraph Pi4["Raspberry Pi 4 (Arch Linux ARM)"]
        M["Metrics Publisher<br/>(Python + paho-mqtt + psutil)<br/>systemd service"]
        B["Mosquitto Broker<br/>:1883"]
        N["Node-RED + Dashboard 2.0<br/>:1880/dashboard<br/>systemd service"]
    end
    Phone["iPhone<br/>MQTT client app"]

    M -- "publish pi4/metrics/*" --> B
    B -- "subscribe pi4/metrics/*" --> N
    B <-- "publish / subscribe<br/>(manual testing)" --> Phone
```

## Repository layout

```
.
├── collector/
│   ├── pi_metrics_publisher.py       # reads CPU temp/load/mem/disk, publishes to MQTT
│   ├── requirements.txt
│   └── pi-metrics-publisher.service  # systemd unit for the publisher
├── mosquitto/
│   └── local.conf                    # broker config: LAN listener + anonymous access
├── node-red/
│   ├── flows.json                    # dashboard flow (import into Node-RED)
│   ├── package.json                  # declares the dashboard node dependency
│   └── node-red.service              # systemd unit for Node-RED
├── LICENSE
└── README.md
```

## MQTT topics

| Topic                         | Payload                          | Retained |
|--------------------------------|-----------------------------------|----------|
| `pi4/metrics/cpu_temp`         | float, °C                         | yes |
| `pi4/metrics/cpu_load`         | float, 1-minute load average      | yes |
| `pi4/metrics/memory_percent`   | float, % RAM used                 | yes |
| `pi4/metrics/disk_percent`     | float, % disk used on `/`         | yes |
| `pi4/metrics/all`               | JSON object with all of the above + timestamp | yes |

Messages are retained so a new subscriber (e.g. the iPhone app, or Node-RED
after a restart) immediately sees the last known value instead of waiting for
the next publish cycle.

## Setup

Tested on Raspberry Pi 4, Arch Linux ARM (`aarch64`).

### 1. Broker

```bash
sudo pacman -S mosquitto
sudo cp mosquitto/local.conf /etc/mosquitto/conf.d/local.conf
sudo sed -i 's/^#include_dir$/include_dir \/etc\/mosquitto\/conf.d/' /etc/mosquitto/mosquitto.conf
sudo systemctl enable --now mosquitto
```

This opens the broker on `0.0.0.0:1883` with anonymous access, which is
fine for a home LAN learning project. See [Security notes](#security-notes)
for how to lock it down.

### 2. Metrics publisher

```bash
sudo pacman -S python-paho-mqtt python-psutil
sudo cp collector/pi-metrics-publisher.service /etc/systemd/system/
sudo systemctl daemon-reload
sudo systemctl enable --now pi-metrics-publisher.service
```

Verify it's working:

```bash
mosquitto_sub -h localhost -t 'pi4/metrics/#' -v
```

### 3. Node-RED dashboard

```bash
npm install -g node-red
cd node-red
npm install          # installs @flowfuse/node-red-dashboard from package.json
node-red --userDir .  # first run: sanity-check it starts cleanly, then Ctrl+C

sudo cp node-red.service /etc/systemd/system/
sudo systemctl daemon-reload
sudo systemctl enable --now node-red.service
```

Open `http://<pi-ip>:1880/dashboard/` in a browser. `flows.json` is loaded
automatically since it already sits in the `node-red/` userDir.

### 4. Connect from an iPhone (optional, for manual testing)

1. Install an MQTT client app (e.g. **MQTT Analyzer**) from the App Store.
2. Make sure the phone is on the same LAN as the Pi.
3. Connect to `<pi-ip>` port `1883`, no TLS, no credentials.
4. Subscribe to `pi4/metrics/#` to watch live readings.
5. Try publishing to any topic, e.g. `test/hello`, and confirm it shows up
   in `mosquitto_sub -t test/hello` on the Pi — this is the quickest way to
   *feel* the publish/subscribe decoupling that MQTT is built around.

## Security notes

This setup uses anonymous, unencrypted MQTT — acceptable for a local
learning project on a trusted home network, but not for anything exposed to
the internet. Natural next steps if you want to harden it:

- Set a username/password with `mosquitto_passwd` and `password_file` in
  `mosquitto.conf`
- Enable TLS on the listener
- Restrict topics per user with an ACL file

## Possible extensions

- Swap the publisher's data source for a real sensor (e.g. BME280 over I2C)
  without touching anything downstream
- Add InfluxDB + Grafana for long-term storage and richer queries instead of
  Node-RED's in-memory charts
- Add a subscriber that reacts to commands (e.g. control a relay/LED from
  the phone) to practice the "control" direction of MQTT, not just telemetry

## License

MIT — see [LICENSE](LICENSE).
