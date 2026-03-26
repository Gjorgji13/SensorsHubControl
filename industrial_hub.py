import random
import sys
import time
import json
import threading
import hmac
import hashlib
from collections import deque
from PySide6.QtCore import Signal, QObject, Qt
from PySide6.QtWidgets import (
    QApplication, QMainWindow, QVBoxLayout, QLabel, QTextEdit,
    QWidget, QGridLayout, QGroupBox, QDoubleSpinBox, QPushButton, QHBoxLayout
)
from matplotlib.backends.backend_qt5agg import FigureCanvasQTAgg
from matplotlib.figure import Figure

from PySide6.QtWidgets import QCheckBox



SECRET_KEY = "PhD_SECRET_2026"

# ===============================
# VIRTUAL HARDWARE
# ===============================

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
        val = random.uniform(low, high)
        VirtualHardware.sensor_drift[sensor] += random.uniform(-0.05, 0.05)
        val += VirtualHardware.sensor_drift[sensor]

        if random.random() < 0.02:
            val += random.uniform(-10, 10)
        if random.random() < 0.01:
            return None
        if sensor == "Vibration" and current_values:
            t = current_values.get("Temperature")
            if t is not None:
                val += (t - 25) * 0.1
        return round(max(low, min(high, val)), 2)

# ===============================
# NODE TYPES
# ===============================

NODE_TYPES = {
    "RoboticArm": ["Temperature", "Vibration", "Power"],
    "CoolingSystem": ["Temperature", "Flow", "Pressure"],
    "Conveyor": ["Vibration", "Power", "Flow"]
}

# ===============================
# SIMULATED MQTT
# ===============================

class SimMQTTBroker:
    """Simple in-memory MQTT broker simulator."""
    def __init__(self):
        self.subscribers = {}

    def subscribe(self, topic, callback):
        if topic not in self.subscribers:
            self.subscribers[topic] = []
        self.subscribers[topic].append(callback)

    def publish(self, topic, payload):
        for sub_topic, callbacks in self.subscribers.items():
            if self.match_topic(sub_topic, topic):
                for cb in callbacks:
                    cb(topic, payload)

    @staticmethod
    def match_topic(sub, pub):
        # very simple + wildcard support
        if "+" in sub:
            parts_sub = sub.split("/")
            parts_pub = pub.split("/")
            if len(parts_sub) != len(parts_pub):
                return False
            for s, p in zip(parts_sub, parts_pub):
                if s != "+" and s != p:
                    return False
            return True
        return sub == pub

BROKER_SIM = SimMQTTBroker()

# ===============================
# SENSOR NODE THREAD
# ===============================

class SensorNodeThread(threading.Thread):
    def __init__(self, node_id):
        super().__init__(daemon=True)
        self.node_id = node_id
        self.node_type = random.choice(list(NODE_TYPES.keys()))
        self.sensors = NODE_TYPES[self.node_type]
        self.interval = 1
        self.status = "RUN"

    def collect(self):
        values = {}
        for s in self.sensors:
            values[s] = VirtualHardware.get_value(s, values)
        return values

    def run(self):
        while True:
            if self.status != "RUN":
                time.sleep(1)
                continue
            sensors = self.collect()
            payload = {
                "timestamp": time.time(),
                "node_id": self.node_id,
                "node_type": self.node_type,
                "sensors": sensors
            }
            payload_str = json.dumps(payload, sort_keys=True)
            signature = hmac.new(
                SECRET_KEY.encode(), payload_str.encode(), hashlib.sha256
            ).hexdigest()
            packet = {"data": payload, "signature": signature}
            BROKER_SIM.publish(f"factory/{self.node_id}/telemetry", json.dumps(packet))
            time.sleep(self.interval)

# ===============================
# SIGNALS
# ===============================

class HubSignals(QObject):
    telemetry = Signal(dict)

# ===============================
# SENSOR GAUGE
# ===============================

class SensorGauge(QWidget):

    def __init__(self, name, min_val=0, max_val=100):
        super().__init__()

        self.name = name
        self.min = min_val
        self.max = max_val
        self.value = min_val

        layout = QVBoxLayout(self)

        self.figure = Figure(figsize=(3,2))
        self.canvas = FigureCanvasQTAgg(self.figure)

        layout.addWidget(self.canvas)

        self.ax = self.figure.add_subplot(111, polar=True)
        self.ax.set_theta_offset(3.1416)
        self.ax.set_theta_direction(-1)
        self.ax.set_ylim(0, 1)

        self.draw_gauge()

    def draw_gauge(self):

        self.ax.clear()

        ratio = (self.value - self.min) / (self.max - self.min)
        angle = ratio * 3.1416

        self.ax.barh(0.5, angle, height=0.4)

        self.ax.set_title(f"{self.name}: {self.value:.1f}")

        self.ax.set_yticklabels([])
        self.ax.set_xticklabels([])

        self.canvas.draw()

    def update(self, value):

        if value is None:
            return

        self.value = value
        self.draw_gauge()

# ===============================
# SENSOR TILE
# ===============================

class SensorTile(QGroupBox):

    def __init__(self, node, sensor):

        super().__init__(f"{node.node_id} - {sensor}")

        self.node = node
        self.sensor = sensor

        layout = QVBoxLayout(self)

        # VALUE
        self.value = QLabel("--")
        self.value.setAlignment(Qt.AlignCenter)
        self.value.setStyleSheet("font-size:26px;color:#00ff41")
        layout.addWidget(self.value)

        # GAUGE
        min_val, max_val = VirtualHardware.sensor_base[sensor]
        self.gauge = SensorGauge(sensor, min_val, max_val)
        layout.addWidget(self.gauge)

        # INTERVAL
        self.interval = QDoubleSpinBox()
        self.interval.setRange(0.1,10)
        self.interval.setValue(node.interval)
        self.interval.setSuffix(" s")
        self.interval.valueChanged.connect(self.change_interval)

        layout.addWidget(self.interval)

        # SENSOR ENABLE
        self.enable = QCheckBox("Enable sensor")
        self.enable.setChecked(True)
        self.enable.stateChanged.connect(self.toggle_sensor)

        layout.addWidget(self.enable)

        # START / STOP
        self.toggle = QPushButton("STOP")
        self.toggle.setCheckable(True)
        self.toggle.clicked.connect(self.toggle_node)

        layout.addWidget(self.toggle)

        # STATUS
        self.status = QLabel("RUNNING")
        self.status.setAlignment(Qt.AlignCenter)
        self.status.setStyleSheet("color:lime")

        layout.addWidget(self.status)


    def change_interval(self,val):
        self.node.interval = val


    def toggle_node(self,checked):

        if checked:
            self.node.status = "STOP"
            self.toggle.setText("START")
            self.status.setText("STOPPED")
            self.status.setStyleSheet("color:red")

        else:
            self.node.status = "RUN"
            self.toggle.setText("STOP")
            self.status.setText("RUNNING")
            self.status.setStyleSheet("color:lime")


    def toggle_sensor(self,state):

        if state:
            if self.sensor not in self.node.sensors:
                self.node.sensors.append(self.sensor)

        else:
            if self.sensor in self.node.sensors:
                self.node.sensors.remove(self.sensor)


    def update(self,v,anomaly=False):

        if v is None:
            self.value.setText("--")
            return

        self.value.setText(str(v))

        color = "#ff0000" if anomaly else "#00ff41"
        self.value.setStyleSheet(f"font-size:26px;color:{color}")

        self.gauge.update(v)

# ===============================
# LIVE CHART
# ===============================

class NodeLiveChart(QWidget):
    def __init__(self, node, sensors):
        super().__init__()
        self.history = {s: deque(maxlen=200) for s in sensors}
        layout = QVBoxLayout(self)
        self.figure = Figure(figsize=(5,3))
        self.canvas = FigureCanvasQTAgg(self.figure)
        layout.addWidget(self.canvas)
        self.ax = self.figure.add_subplot(111)
        self.lines = {}
        for s in sensors:
            line, = self.ax.plot([], [], label=s)
            self.lines[s] = line
        self.ax.legend()

    def update(self, data):
        for s,v in data.items():
            if s in self.history:
                self.history[s].append(v)
        for s,line in self.lines.items():
            y=list(self.history[s])
            x=list(range(len(y)))
            line.set_data(x,y)
        self.ax.relim()
        self.ax.autoscale_view()
        self.canvas.draw()



class FactoryFloor(QWidget):

    def __init__(self):

        super().__init__()

        self.layout = QGridLayout(self)

        self.nodes = {}

    def add_node(self, node_id):

        label = QLabel(node_id)

        label.setAlignment(Qt.AlignCenter)

        label.setStyleSheet("""
        background-color: green;
        color: white;
        font-weight: bold;
        padding:10px;
        border-radius:6px;
        """)

        pos = len(self.nodes)

        self.layout.addWidget(label, pos//4, pos%4)

        self.nodes[node_id] = label

    def set_status(self, node_id, anomaly):

        if node_id not in self.nodes:
            return

        color = "red" if anomaly else "green"

        self.nodes[node_id].setStyleSheet(f"""
        background-color:{color};
        color:white;
        font-weight:bold;
        padding:10px;
        border-radius:6px;
        """)

# ===============================
# INDUSTRIAL HUB
# ===============================

class IndustrialHub(QMainWindow):
    def __init__(self):
        super().__init__()
        self.setWindowTitle("Industrial IoT Hub")
        self.signals = HubSignals()
        self.signals.telemetry.connect(self.process)
        self.tiles = {}
        self.history = {}
        self.charts = {}
        self.node_registry = {}
        self.nodes = []
        self.init_ui()
        self.init_mqtt()

    def init_ui(self):
        central = QWidget()
        layout = QVBoxLayout(central)
        ctrl = QHBoxLayout()
        self.start_btn = QPushButton("START")
        self.stop_btn = QPushButton("STOP")
        ctrl.addWidget(self.start_btn)
        ctrl.addWidget(self.stop_btn)
        self.start_btn.clicked.connect(self.start_nodes)
        self.stop_btn.clicked.connect(self.stop_nodes)
        layout.addLayout(ctrl)
        self.grid = QGridLayout()
        layout.addLayout(self.grid)
        self.log = QTextEdit()
        self.log.setReadOnly(True)
        layout.addWidget(self.log)
        self.chart_layout = QVBoxLayout()
        layout.addLayout(self.chart_layout)
        self.setCentralWidget(central)
        self.factory_map = FactoryFloor()
        layout.addWidget(self.factory_map)

    def init_mqtt(self):
        # Subscribe to all node telemetry in the simulated broker
        BROKER_SIM.subscribe("factory/+/telemetry", self.on_message)

    def setup_nodes_ui(self, nodes_sensors):

        for node_id, sensors in nodes_sensors.items():

            node = next(n for n in self.nodes if n.node_id == node_id)

            chart = NodeLiveChart(node_id, sensors)
            self.charts[node_id] = chart
            self.chart_layout.addWidget(chart)
            self.factory_map.add_node(node_id)

            for s in sensors:
                key = f"{node_id}_{s}"

                tile = SensorTile(node, s)

                self.tiles[key] = tile

                i = len(self.tiles)

                self.grid.addWidget(tile, i // 4, i % 4)

    def start_nodes(self):
        for n in self.nodes:
            n.status = "RUN"

    def stop_nodes(self):
        for n in self.nodes:
            n.status = "STOP"

    def on_message(self, topic, payload):
        try:
            packet = json.loads(payload)
            data = packet["data"]
            sig = hmac.new(SECRET_KEY.encode(), json.dumps(data, sort_keys=True).encode(), hashlib.sha256).hexdigest()
            if sig != packet["signature"]:
                print("[HUB] Signature mismatch")
                return
            self.signals.telemetry.emit(data)
        except Exception as e:
            print("[HUB] MQTT processing error:", e)

    def process(self, payload):

        node = payload["node_id"]
        sensors = payload["sensors"]

        self.node_registry[node] = time.time()

        if node not in self.history:
            self.history[node] = {}

        if node not in self.charts:
            chart = NodeLiveChart(node, list(sensors.keys()))
            self.charts[node] = chart
            self.chart_layout.addWidget(chart)

        node_anomaly = False  # track if ANY sensor is abnormal

        for s, v in sensors.items():

            if s not in self.history[node]:
                self.history[node][s] = deque(maxlen=200)

            self.history[node][s].append(v)

            key = f"{node}_{s}"

            tile = self.tiles.get(key)

            if tile:

                anomaly = self.detect(self.history[node][s], v)

                if anomaly:
                    node_anomaly = True

                tile.update(v, anomaly)

        # update node color on factory map
        self.factory_map.set_status(node, node_anomaly)

        # update charts
        self.charts[node].update(sensors)

    def detect(self, data, value):
        if value is None: return False
        nums = [x for x in data if x is not None]
        if len(nums)<20: return False
        avg = sum(nums)/len(nums)
        std = (sum((x-avg)**2 for x in nums)/len(nums))**0.5
        return abs(value-avg) > 2.5*std

# ===============================
# MAIN
# ===============================

if __name__ == "__main__":
    app = QApplication(sys.argv)
    hub = IndustrialHub()

    # Start simulated nodes
    node_ids = [f"NODE_{i+1}" for i in range(3)]
    for node_id in node_ids:
        node = SensorNodeThread(node_id)
        node.start()
        hub.nodes.append(node)
        hub.setup_nodes_ui({node_id: node.sensors})
        time.sleep(0.5)

    hub.show()
    sys.exit(app.exec())