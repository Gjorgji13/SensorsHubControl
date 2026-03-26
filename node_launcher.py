import subprocess
import sys
import time
import random

NODE_TYPES = [
    "RoboticArm",
    "CoolingSystem",
    "Conveyor"
]

NODE_COUNT = 100

processes = []

print(f"Starting {NODE_COUNT} IIoT nodes...")

for i in range(NODE_COUNT):

    node_type = random.choice(NODE_TYPES)
    node_id = f"NODE_{i+1}"

    p = subprocess.Popen([
        sys.executable,
        "universal_node.py",
        node_id,
        node_type
    ])

    processes.append(p)

    time.sleep(0.05)

print("All nodes started.")

try:
    while True:
        time.sleep(5)

except KeyboardInterrupt:
    print("Stopping nodes...")
    for p in processes:
        p.terminate()
