# Intrusion Detection System using IoT System

An ESP32-C5 based intrusion detection system that uses an RC522 RFID reader, WiFi client monitoring, MQTT messaging, and a Telegram control interface.

The firmware scans RFID cards, checks each UID against the allowed user list, publishes scan events over MQTT, reports unknown card attempts as alerts, and monitors devices connected to the ESP32-C5 access point.

## Key Features

- RFID card scanning with RC522 over SPI.
- UID-to-user mapping for known cards.
- Unknown-card detection with alert status.
- MQTT publishing for RFID scans, alerts, and connected WiFi clients.
- ESP32-C5 dual WiFi mode:
  - Station mode connects to an existing hotspot.
  - Access point mode allows nearby devices to connect to the ESP32-C5.
- Telegram-based monitoring and control script.
- Auto-blocking logic for repeated unknown UID attempts.
- Replay-detection alert logic for repeated valid scans.

## Hardware Used

- ESP32-C5 development board.
- RC522 RFID reader module.
- RFID cards or tags.
- WiFi network or hotspot.
- MQTT broker, such as Eclipse Mosquitto.
- System running Python for the Telegram/MQTT bridge.

## RC522 Pin Mapping

| RC522 Signal | ESP32-C5 GPIO |
| --- | --- |
| MISO | GPIO 2 |
| MOSI | GPIO 7 |
| SCK | GPIO 6 |
| SDA / CS | GPIO 10 |
| RST | GPIO 4 |

## Project Structure

```text
.
|-- data/
|   |-- info.txt
|   `-- Install.ps1
|-- ids/
|   |-- main/
|   |   |-- ids.c
|   |   `-- idf_component.yml
|   |-- managed_components/
|   |-- CMakeLists.txt
|   |-- dependencies.lock
|   `-- sdkconfig
|-- doc/
|    |-- report.pdf
|    `-- slide.pdf
|-- run/
|   |-- esp32-c5.ps1
|   `-- mosquitto.ps1
|-- test/
|   `-- esp32-c5/
|-- ui/
|   |-- telegram.py
|   `-- img
|-- LICENSE
|-- README.md
```

## Firmware Overview

The main ESP32-C5 firmware is located at:

```text
ids/main/ids.c
```

It performs these tasks:

1. Initializes WiFi in AP plus STA mode.
2. Connects to the configured WiFi network.
3. Starts the MQTT client.
4. Initializes the RC522 RFID reader.
5. Reads RFID UIDs continuously.
6. Maps known UIDs to user names.
7. Publishes scan events to MQTT.
8. Publishes alerts for unknown cards.
9. Publishes connected WiFi client information when the AP client list changes.

## MQTT Topics

| Topic | Purpose |
| --- | --- |
| `rfid/scan` | Publishes every RFID scan event. |
| `rfid/alert` | Publishes unknown-card alert events. |
| `rfid/clients` | Publishes connected WiFi client MAC and RSSI data. |

Example scan payload:

```json
{
  "name": "Demo",
  "uid": "00000000",
  "status": "OK"
}
```

Example client payload:

```json
{
  "clients": [
    {
      "mac": "AA:BB:CC:DD:EE:FF",
      "rssi": -45
    }
  ]
}
```

## Configuration

Work inside `IDS-IoT/`. Copy `ids/main/local_config.example.h` to `ids/main/local_config.h` locally and supply private Wi-Fi, AP, MQTT and RFID enrollment values. The local header is ignored by Git. For the reference C files, use the same private header when compiling them in the ESP-IDF project.

Set the local environment variables `IDS_TELEGRAM_BOT_TOKEN`, `IDS_TELEGRAM_CHAT_ID`, `IDS_TELEGRAM_ADMIN_ID` and `IDS_MQTT_BROKER` (defaults to localhost) before starting the bridge. `IDS_ALLOWED_USERS` is a JSON object mapping enrolled eight-character UID hex strings to names; it defaults to an empty map. Missing credentials stop the bridge before any network connection.

Rotate any previously published credentials at their provider, including the Telegram token and Wi-Fi passwords. Removing them from current source does not revoke them or erase Git history. Keep RFID and Wi-Fi telemetry on an isolated, access-controlled network: the current MQTT transport is plaintext. Do not expose the broker publicly. RFID UID matching is a demonstration, not a secure door-access authentication mechanism.

## ESP-IDF Requirements

- ESP-IDF installed and activated.
- ESP32-C5 target support available in ESP-IDF.
- USB driver installed for the ESP32-C5 board.
- Python available for ESP-IDF tools.

The firmware uses the ESP-IDF component manager dependency:

```yaml
espressif/mqtt: '*'
```

## Build and Flash

Open an ESP-IDF terminal, then run:

```powershell
cd IDS-IoT/ids
idf.py set-target esp32c5
idf.py menuconfig
idf.py build
idf.py flash monitor
```

If the build folder needs to be cleaned first:

```powershell
idf.py fullclean
idf.py build
```

The helper script in `run/esp32-c5.ps1` lists the common ESP-IDF commands used for this project.

## MQTT Broker

This project can use Eclipse Mosquitto as the MQTT broker.

Example broker commands:

```powershell
cd D:\Mosquitto
.\mosquitto.exe -c .\mosquitto.conf -v
```

Subscribe to RFID scan events:

```powershell
.\mosquitto_sub.exe -h <broker-ip> -t rfid/scan -v
```

The helper script `run/mosquitto.ps1` contains the broker and subscriber commands used during development.

## Telegram Monitoring Script

The Telegram and MQTT bridge is located at:

```text
ui/telegram.py
```

Install Python dependencies:

```powershell
pip install -r IDS-IoT/ui/requirements.txt
```

Run the script:

```powershell
python IDS-IoT/ui/telegram.py
```

The script subscribes to:

- `rfid/scan`
- `rfid/clients`

It sends Telegram messages for:

- Unknown RFID scan attempts.
- Repeated unknown UID attempts.
- Repeated valid-card scans.
- New devices connected to the ESP32-C5 access point.

## Telegram Commands

| Command | Description |
| --- | --- |
| `menu` | Show available commands. |
| `history` | Show RFID UID scan history. |
| `alert` | Show alert summary. |
| `connection` | Show latest connected WiFi device. |
| `count` | Show all connected WiFi devices. |
| `block <UID>` | Block a UID manually. |
| `unblock <UID>` | Unblock a UID and reset counters. |
| `<name>` | Show UID information for a known user name. |

## Testing and Reference Files

The `test/esp32-c5/` folder contains experimental and reference C files for MQTT, RFID UID reading, and ESP32-C5 workflow testing.

Keep development RFID scan logs local; they must not be committed.

## Documentation

- [Report](IDS-IoT/doc/pdf/report.pdf)
- [Presentation](IDS-IoT/doc/pdf/slide.pdf)
- [Testing](https://youtu.be/7MgyB5kLQ8M)

## License

This project is licensed under the terms in `MIT LICENSE`.
