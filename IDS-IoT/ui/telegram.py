import json
import os
import re
import time
import threading
from datetime import datetime

import requests
import paho.mqtt.client as mqtt

# ---------- CONFIG ----------
# Set these only in the local process environment. Never commit real credentials.
BOT_TOKEN = os.environ.get("IDS_TELEGRAM_BOT_TOKEN", "")
BROKER = os.environ.get("IDS_MQTT_BROKER", "localhost")
CHAT_ID = None
ADMIN_ID = None
users = {}
name_to_uid = {}

def load_config():
    global CHAT_ID, ADMIN_ID, users, name_to_uid
    if not BOT_TOKEN:
        raise ValueError("Set IDS_TELEGRAM_BOT_TOKEN")
    try:
        CHAT_ID = int(os.environ["IDS_TELEGRAM_CHAT_ID"])
        ADMIN_ID = int(os.environ["IDS_TELEGRAM_ADMIN_ID"])
        mapping = json.loads(os.environ.get("IDS_ALLOWED_USERS", "{}"))
        if not isinstance(mapping, dict) or any(
            not re.fullmatch(r"[0-9A-Fa-f]{8}", key)
            or not isinstance(value, str) or not value.strip()
            for key, value in mapping.items()
        ):
            raise ValueError("Invalid UID map")
        users = {key.upper(): value for key, value in mapping.items()}
        name_to_uid = {value.lower(): key for key, value in users.items()}
    except (KeyError, ValueError, TypeError) as exc:
        raise ValueError("Set valid IDS_TELEGRAM_CHAT_ID, IDS_TELEGRAM_ADMIN_ID and IDS_ALLOWED_USERS") from exc

def authorized_message(message):
    if not isinstance(message, dict):
        return False
    sender = message.get("from")
    chat = message.get("chat")
    return (
        ADMIN_ID is not None and CHAT_ID is not None
        and isinstance(sender, dict) and isinstance(chat, dict)
        and sender.get("id") == ADMIN_ID and chat.get("id") == CHAT_ID
        and isinstance(message.get("text"), str)
    )

# ---------- STATE ----------
uid_count = {}        # live
max_uid_count = {}    # max (for display)
ok_counter = {}       # replay detection
alert_counter = {}    # ALERT count per UID
blocked = set()

# history store: uid -> {name, ok_count, alert_count}
history_map = {}

# WiFi
wifi_clients = []
known_devices = set()

# Telegram control
last_update_id = 0
last_query_text = ""
last_query_time = 0
QUERY_COOLDOWN = 2

lock = threading.Lock()

# ---------- UTIL ----------
def get_time():
    return datetime.now().strftime("%d/%m/%Y %H:%M:%S")

def send(msg):
    try:
        requests.post(
            f"https://api.telegram.org/bot{BOT_TOKEN}/sendMessage",
            data={"chat_id": CHAT_ID, "text": msg},
            timeout=3
        ).raise_for_status()
    except requests.RequestException as exc:
        print("Telegram request failed:", type(exc).__name__)

# ---------- MQTT ----------
def on_msg(client, userdata, msg):
    global wifi_clients, known_devices
    if msg.topic not in {"rfid/scan", "rfid/clients"} or len(msg.payload) > 16384:
        return

    # ---------- WIFI ----------
    if msg.topic == "rfid/clients":
        try:
            data = json.loads(msg.payload.decode())
            if not isinstance(data, dict) or not isinstance(data.get("clients"), list):
                return
            wifi_clients = [d for d in data["clients"][:10] if isinstance(d, dict)]

            current = set()
            for d in wifi_clients:
                mac = d.get("mac")
                rssi = d.get("rssi")

                if not mac:
                    continue

                current.add(mac)

                if mac not in known_devices:
                    known_devices.add(mac)
                    send(
                        f"🚨 WiFi ALERT\n"
                        f"Time : {get_time()}\n"
                        f"MAC : {mac}\n"
                        f"RSSI : {rssi}"
                    )

            known_devices.intersection_update(current)
        except (ValueError, TypeError, UnicodeError):
            print("Ignored malformed client message")
        return

    # ---------- RFID ----------
    try:
        data = json.loads(msg.payload.decode())
    except (ValueError, TypeError, UnicodeError):
        return

    if not isinstance(data, dict):
        return
    uid = data.get("uid")
    status = data.get("status")
    if not isinstance(uid, str) or not re.fullmatch(r"[0-9A-Fa-f]{8}", uid) or status not in {"OK", "ALERT"}:
        return
    uid = uid.upper()
    # Never trust a broker-supplied success status for an unknown UID.
    if uid not in users:
        status = "ALERT"
    name = users.get(uid, "Unknown")

    if not uid or uid in blocked:
        return

    with lock:
        uid_count[uid] = uid_count.get(uid, 0) + 1
        count = uid_count[uid]

        if uid not in max_uid_count or count > max_uid_count[uid]:
            max_uid_count[uid] = count

        # history
        if uid not in history_map:
            history_map[uid] = {"name": name, "ok": 0, "alert": 0}

    # ---------- OK ----------
    if status == "OK":
        print(f"[OK] {name} ({uid}) Count:{count}")

        with lock:
            ok_counter[uid] = ok_counter.get(uid, 0) + 1
            history_map[uid]["ok"] += 1

        if ok_counter[uid] % 5 == 0:
            send(
                f"⚠️ REPLAY ATTACK\n"
                f"Time : {get_time()}\n"
                f"UID : {uid}\n"
                f"Name : {name}\n"
                f"Scans : {ok_counter[uid]}"
            )
        return

    # ---------- ALERT ----------
    print(f"[ALERT] {uid} Count:{count}")

    with lock:
        alert_counter[uid] = alert_counter.get(uid, 0) + 1
        history_map[uid]["alert"] += 1

    if count >= 5:
        blocked.add(uid)
        send(
            f"🚫 AUTO BLOCKED\n"
            f"Time : {get_time()}\n"
            f"UID : {uid}\n"
            f"Name : {name}\n"
            f"Attempts : {count}"
        )
        return

    send(
        f"🚨 THREAT ALERT\n"
        f"Time : {get_time()}\n"
        f"UID : {uid}\n"
        f"Name : {name}\n"
        f"Attempts : {count}"
    )

def on_connect(client, userdata, flags, reason_code, properties):
    if reason_code == 0:
        client.subscribe("rfid/scan")
        client.subscribe("rfid/clients")

def mqtt_loop():
    client = mqtt.Client(mqtt.CallbackAPIVersion.VERSION2)
    client.on_connect = on_connect
    client.on_message = on_msg
    client.connect(BROKER, 1883, 60)
    client.loop_forever()

# ---------- TELEGRAM ----------
def tg_loop():
    global last_update_id, last_query_text, last_query_time

    url = f"https://api.telegram.org/bot{BOT_TOKEN}/getUpdates"

    while True:
        try:
            response = requests.get(
                url,
                params={"offset": last_update_id + 1, "timeout": 30},
                timeout=35
            )
            response.raise_for_status()
            res = response.json()
            if not isinstance(res, dict) or not isinstance(res.get("result"), list):
                time.sleep(1)
                continue

            for upd in res.get("result", []):
                last_update_id = upd["update_id"]
                msg = upd.get("message")

                if not authorized_message(msg):
                    continue

                text = msg.get("text", "")
                lower = text.lower().strip()
                clean = ''.join(c for c in lower if c.isalnum())

                now = time.time()
                if lower == last_query_text and now - last_query_time < QUERY_COOLDOWN:
                    continue

                last_query_text = lower
                last_query_time = now

                # ---------- MENU ----------
                if clean == "menu":
                    send(
                        "📋 Menu:\n"
                        "history → RFID UID history\n"
                        "alert → alert summary\n"
                        "connection → latest WiFi device\n"
                        "count → all WiFi devices\n"
                        "block <UID>\n"
                        "unblock <UID>\n"
                        "<name> → UID info"
                    )
                    continue

                # ---------- NAME ----------
                if clean in name_to_uid:
                    uid = name_to_uid[clean]
                    with lock:
                        count = max_uid_count.get(uid, 0)

                    send(
                        f"UID : {uid}\n"
                        f"Permission : Access\n"
                        f"Count : {count}"
                    )
                    continue

                # ---------- HISTORY ----------
                if clean == "history":
                    msg_out = ""
                    with lock:
                        for uid, data in history_map.items():
                            perm = "Access" if data["alert"] == 0 else "Denied"
                            count = data["ok"] + data["alert"]
                            msg_out += (
                                f"UID : {uid}\n"
                                f"Name : {data['name']}\n"
                                f"Permission : {perm}\n"
                                f"Count : {count}\n\n"
                            )
                    send(msg_out or "No history")
                    continue

                # ---------- ALERT ----------
                if clean == "alert":
                    msg_out = ""
                    with lock:
                        for uid, count in alert_counter.items():
                            msg_out += (
                                f"UID : {uid}\n"
                                f"Permission : Denied\n"
                                f"Count : {count}\n\n"
                            )
                    send(msg_out or "No alerts")
                    continue

                # ---------- CONNECTION ----------
                if clean == "connection":
                    if wifi_clients:
                        d = wifi_clients[0]
                        send(
                            f"Device 1\nMAC : {d.get('mac')}\nRSSI : {d.get('rssi')}"
                        )
                    else:
                        send("No device")
                    continue

                # ---------- COUNT ----------
                if clean == "count":
                    msg_out = ""
                    for i, d in enumerate(wifi_clients, 1):
                        msg_out += (
                            f"Device {i}\n"
                            f"MAC : {d.get('mac')}\n"
                            f"RSSI : {d.get('rssi')}\n\n"
                        )
                    send(msg_out or "No devices")
                    continue

                # ---------- BLOCK ----------
                if lower.startswith("block "):
                    uid = text.split()[1].upper()
                    blocked.add(uid)
                    send(f"Blocked : {uid}")
                    continue

                # ---------- UNBLOCK ----------
                if lower.startswith("unblock "):
                    uid = text.split()[1].upper()
                    blocked.discard(uid)
                    uid_count[uid] = 0
                    ok_counter[uid] = 0
                    send(f"Unblocked : {uid}")
                    continue

                send("Invalid command")

        except (requests.RequestException, ValueError, TypeError, KeyError) as exc:
            print("Telegram polling failed:", type(exc).__name__)
            time.sleep(1)

# ---------- MAIN ----------
if __name__ == "__main__":
    load_config()
    print("IDS in IoT (ESP32-C5 to RC522)")

    threading.Thread(target=mqtt_loop, daemon=True).start()
    threading.Thread(target=tg_loop, daemon=True).start()

    while True:
        time.sleep(1)