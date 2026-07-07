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

## Screenshot

![Node-RED dashboard showing four live gauges (CPU temperature, CPU load, memory, disk) and a CPU temperature history line chart](docs/screenshots/dashboard.png)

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

Three independent OS processes, each supervised by its own systemd unit,
talking to each other only through the broker:

```mermaid
flowchart TB
    subgraph systemd["systemd (boot order via After=/Requires=)"]
        direction LR
        S1["mosquitto.service"] --> S2["pi-metrics-publisher.service"]
        S1 --> S3["node-red.service"]
    end
```

Nothing in this graph talks directly to anything else outside of MQTT —
the publisher never imports Node-RED, and Node-RED never imports the
publisher. That indirection through the broker is the actual point of the
exercise (see [Design decisions](#design-decisions--mqtt-concepts-in-practice)
below).

## Module breakdown

| Module | Technology | Responsibility | Why this, not something else |
|---|---|---|---|
| **Broker** | Mosquitto 2.1 | Central message router. Accepts connections, matches topic subscriptions, forwards/retains messages. Has zero knowledge of what a "CPU temperature" is — it only ever sees topic strings and byte payloads. | Reference MQTT implementation, ships in the Arch repos, trivial resource footprint (~2MB RSS) |
| **Publisher** (`collector/`) | Python 3, `paho-mqtt`, `psutil` | Reads real host state (thermal zone, load average, memory, disk) every `POLL_INTERVAL` seconds and publishes each metric to its own topic, plus a combined JSON topic. | `psutil`/`/sys/class/thermal` need no extra hardware or drivers; `paho-mqtt` is the de-facto reference client library used in most MQTT tutorials and production code alike |
| **Visualization** (`node-red/`) | Node-RED + `@flowfuse/node-red-dashboard` (Dashboard 2.0) | Subscribes to `pi4/metrics/#`, maps payloads onto gauges and a time-series chart, serves the dashboard over HTTP/WebSocket. | The flow graph makes "subscribe → transform → render" inspectable and extensible without writing any frontend code; Dashboard 2.0 (not the deprecated `node-red-dashboard`) is the maintained option going forward |
| **Process supervision** | systemd | Starts the broker before its dependents (`Requires=`/`After=`), restarts the publisher on failure, survives reboots. | Native to the OS — no extra runtime (e.g. supervisord, pm2) needed |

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

## Design decisions & MQTT concepts in practice

This section is the "why", for anyone using the project to actually learn
the protocol rather than just run it.

**QoS 0, deliberately.** All publishes use QoS 0 (at-most-once, fire and
forget). For telemetry that repeats every 5 seconds, losing an occasional
sample is invisible — the next one is seconds away — so paying for QoS 1's
PUBACK round trip (or QoS 2's four-packet handshake) buys nothing here. QoS
1 would start to matter for anything that represents a *transition* rather
than a *state* (e.g. "a button was pressed"), where a dropped message is a
lost event, not just a stale reading.

**`retain=true` solves the late-joiner problem.** Without it, a client that
subscribes to `pi4/metrics/cpu_temp` sees nothing until the next publish —
up to 5 seconds of a blank dashboard, or a phone app that looks broken on
first connect. With retain, the broker hands the subscriber the last known
value immediately on subscribe, before any new publish happens. This is
exactly what made the iPhone app show data the instant you subscribed in
testing, instead of needing to wait.

**Topic hierarchy is a convention, not something the broker enforces.**
`pi4/metrics/<metric>` was chosen so the namespace can grow without
redesigning anything: a second Pi becomes `pi5/metrics/...`, and command/
control messages (not implemented here) would live in a sibling branch like
`pi4/commands/<target>`, subscribed to with `pi4/metrics/#` or
`+/metrics/cpu_temp` across all Pis using MQTT's `+`/`#` wildcards.

**The broker is the whole point.** The publisher script has no idea Node-RED
or an iPhone exist; it just publishes into the broker and moves on. Node-RED
and the phone don't know about each other either. That mutual ignorance is
what makes the system easy to extend later — plugging in InfluxDB is "one
more subscriber," not a change to the publisher. Below is what that
decoupling looks like on the wire:

```mermaid
sequenceDiagram
    participant P as Publisher (systemd)
    participant B as Mosquitto Broker
    participant N as Node-RED Dashboard
    participant PH as iPhone (MQTT app)

    loop every 5s
        P->>B: PUBLISH pi4/metrics/cpu_temp (QoS 0, retain=true)
        B-->>N: forward (subscribed to pi4/metrics/#)
    end

    Note over PH,B: Phone subscribes late, mid-stream
    PH->>B: SUBSCRIBE pi4/metrics/#
    B-->>PH: last retained value, delivered immediately

    PH->>B: PUBLISH test/hello (manual test)
    Note over B,P: Publisher never sees this —<br/>it isn't subscribed to test/hello
```

**Process supervision mirrors the message dependency graph.** Both
`pi-metrics-publisher.service` and `node-red.service` declare
`Requires=mosquitto.service` and `After=network-online.target`, so systemd
always brings the broker up first on boot; `Restart=on-failure` on the
publisher means a transient broker restart doesn't leave metrics
permanently stalled.

## Tested environment

| Component | Version |
|---|---|
| Hardware | Raspberry Pi 4 |
| OS | Arch Linux ARM, `aarch64`, kernel `7.0.9-1-aarch64-ARCH` |
| Mosquitto | 2.1.2 |
| Python | 3.14.5 |
| `paho-mqtt` | 1.6.1 |
| `psutil` | 7.2.2 |
| Node.js | v24.14.1 |
| npm | 11.14.1 |
| Node-RED | v5.0.1 |
| `@flowfuse/node-red-dashboard` | 1.30.2 |

`collector/requirements.txt` and `node-red/package.json` pin these exact
versions; newer minor/patch releases will very likely work but haven't been
verified against this flow, especially given the Dashboard 2.0 config-node
schema fragility documented [below](#engineering-notes-debugging-dashboard-20).

## Setup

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

## Engineering notes: debugging Dashboard 2.0

`node-red/flows.json` targets `@flowfuse/node-red-dashboard` ("Dashboard
2.0"), which replaced the older `node-red-dashboard` and quietly changed the
config schema. None of these fail loudly with a schema error — they fail at
runtime with a generic stack trace — which made them worth writing down:

- **Config-node hierarchy.** Dashboard 2.0 widgets resolve through a chain:
  `ui-theme → ui-base → ui-page → ui-group → widget`. The `ui-base` node
  needs its own `path` (the dashboard's mount point, e.g. `/dashboard`)
  *separately* from each `ui-page`'s `path`. Omitting it on `ui-base`
  produced `TypeError: path must be a string...` immediately followed by
  `Error: Circular config node dependency detected: page1` — a misleading
  second error that was really just fallout from the first node failing to
  initialize.
- **Gauges use `segments`, not `colors`/`seg1`/`seg2`.** The old
  Dashboard 1.0 gauge schema (`colors: [...]`, `seg1`, `seg2`) is silently
  ignored by Dashboard 2.0's `ui-gauge`, which instead expects
  `segments: [{color, from}, ...]`. Using the old fields doesn't error at
  deploy time — it crashes at runtime with
  `Cannot read properties of undefined (reading 'forEach')` on every
  incoming message.
- **Charts need an explicit value mapping.** `ui-chart` expects
  `yAxisProperty: "payload"` and `yAxisPropertyType: "msg"` to know it should
  plot `msg.payload` directly. Without them it defaults to treating the
  payload as an object and looking for a named key on it — a plain number
  has no such key, so every point silently evaluates to nothing, the chart
  renders with zero data, and the y-axis is stuck at the default empty range
  (`0`–`1`). Nothing in the log indicates this; the fix was found by reading
  the installed node's source in `node_modules/@flowfuse/node-red-dashboard`
  rather than the docs.

The general lesson: when an npm package major-version-bumps a *config node
schema* rather than an API, old example flows found online (or generated
from memory of the older API) will load without error and then do nothing —
worth checking the installed node's own `defaults` object in its `.html`/`.js`
source when a widget renders empty.

## Possible extensions

- Swap the publisher's data source for a real sensor (e.g. BME280 over I2C)
  without touching anything downstream
- Add InfluxDB + Grafana for long-term storage and richer queries instead of
  Node-RED's in-memory charts
- Add a subscriber that reacts to commands (e.g. control a relay/LED from
  the phone) to practice the "control" direction of MQTT, not just telemetry

## License

MIT — see [LICENSE](LICENSE).
