import socket
import json
import time
import hmac
import hashlib
import random
import sys

SECRET_KEY = "PhD_SECRET_2026"
TCP_PORT = 5055
HOST = "127.0.0.1"


class VirtualHardware:
    sensor_base = {
        "Temperature": (20, 35),
        "Humidity": (40, 90),
        "Pressure": (950, 1050),
        "Smoke": (0, 120),
        "Vibration": (0, 5),
        "Power": (5, 500),
        "Light": (100, 1000),
        "Flow": (10, 50)
    }

    sensor_drift = {s: 0 for s in sensor_base}

    @staticmethod
    def get_value(sensor, current_values=None):
        low, high = VirtualHardware.sensor_base[sensor]
        val = round(random.uniform(low, high), 2)

        # Apply drift
        VirtualHardware.sensor_drift[sensor] += random.uniform(-0.05, 0.05)
        val += VirtualHardware.sensor_drift[sensor]

        # Occasional spike
        if random.random() < 0.02:
            val += random.uniform(-10, 10)

        # Occasional failure
        if random.random() < 0.01:
            val = None

        # Interdependent sensor example
        if sensor == "Vibration" and current_values:
            temp = current_values.get("Temperature")
            if val is not None and temp is not None:
                val += (temp - 25) * 0.1

        return val


NODE_TYPES = {
    "RoboticArm": ["Temperature", "Vibration", "Power"],
    "CoolingSystem": ["Temperature", "Flow", "Pressure"],
    "Conveyor": ["Vibration", "Power", "Flow"]
}


def wait_for_hub(node_id):
    print(f"[NODE] {node_id} waiting for hub...")

    while True:
        try:
            with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as s:
                s.settimeout(2)
                s.connect((HOST, TCP_PORT))
            print(f"[NODE] {node_id} connected to hub.")
            return
        except Exception:
            time.sleep(2)


def run_node(node_id, node_type=None):

    node_type = node_type or random.choice(list(NODE_TYPES.keys()))
    sensors = NODE_TYPES[node_type]

    print(f"[NODE] {node_id} running type {node_type} with sensors {sensors}")

    current_config = {"status": "RUN", "interval": 1.0}

    # Wait for hub before starting telemetry
    wait_for_hub(node_id)

    while True:

        values = {}

        if current_config["status"] == "RUN":
            for s in sensors:
                val = VirtualHardware.get_value(s, current_values=values)
                values[s] = val
        else:
            # Node alive but sensors paused
            for s in sensors:
                values[s] = None

        payload = {
            "timestamp": time.time(),
            "node_id": node_id,
            "node_type": node_type,
            "sensors": values
        }

        payload_str = json.dumps(payload, sort_keys=True)

        signature = hmac.new(
            SECRET_KEY.encode(),
            payload_str.encode(),
            hashlib.sha256
        ).hexdigest()

        packet = {"data": payload, "signature": signature}

        try:
            with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as s:

                s.settimeout(2)
                s.connect((HOST, TCP_PORT))

                msg = json.dumps(packet).encode()
                size = len(msg).to_bytes(4, "big")

                s.sendall(size + msg)

                resp = s.recv(1024)

                if resp:
                    config = json.loads(resp.decode(errors="ignore"))
                    current_config.update(config)

        except (ConnectionRefusedError, socket.timeout):
            # Hub temporarily unavailable
            time.sleep(2)
            continue

        except Exception as e:
            print(f"[{node_id} ERROR]: {e}")

        # IMPORTANT: respect interval
        time.sleep(current_config["interval"])


if __name__ == "__main__":

    node_id = sys.argv[1] if len(sys.argv) > 1 else "NODE_1"
    node_type = sys.argv[2] if len(sys.argv) > 2 else None

    run_node(node_id, node_type)

