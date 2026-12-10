#!/usr/bin/env python3
"""
display_presence_service.py

Controls a Wayland HDMI output using presence detected by a VL53L0X sensor.
"""

import time
import subprocess
from collections import deque

import board
import busio
import adafruit_vl53l0x


# Configuration

POLL_INTERVAL = 0.2

TURN_ON_DISTANCE_CM = 80.0
TURN_OFF_DISTANCE_CM = 100.0
ABSENCE_TIMEOUT = 5

MOVING_AVERAGE_WINDOW = 5

MIN_VALID_DISTANCE_CM = 5.0
MAX_VALID_DISTANCE_CM = 120.0

MEASUREMENT_TIMING_BUDGET_US = 200000

DISPLAY_OUTPUT = "HDMI-A-1"

DISPLAY_ON_CMD = [
    "wlr-randr", "--output", DISPLAY_OUTPUT, "--on"
]
DISPLAY_OFF_CMD = [
    "wlr-randr", "--output", DISPLAY_OUTPUT, "--off"
]


# Display Control

def get_display_state():
    """
    Return True if enabled, False if disabled, or None if unknown.

    Reads the output listing from wlr-randr and looks for the configured
    output's Enabled field.
    """
    try:
        result = subprocess.run(
            ["wlr-randr"],
            check=True,
            capture_output=True,
            text=True,
            timeout=5,
        )
    except (OSError, subprocess.SubprocessError) as error:
        print(f"[DISPLAY WARNING] Could not query display state: {error}")
        return None

    output_found = False
    in_target_output = False

    for line in result.stdout.splitlines():
        # Output headings are not indented; their first word is the output name.
        if line and not line[0].isspace():
            in_target_output = line.split()[0] == DISPLAY_OUTPUT
            output_found = output_found or in_target_output
            continue

        if in_target_output:
            line = line.strip()

            if line.startswith("Enabled:"):
                value = line.split(":", 1)[1].strip().lower()

                if value == "yes":
                    return True
                if value == "no":
                    return False

    if not output_found:
        print(f"[DISPLAY WARNING] Output {DISPLAY_OUTPUT} was not found.")
    else:
        print(f"[DISPLAY WARNING] No Enabled field found for {DISPLAY_OUTPUT}.")

    return None


def set_display_power(enabled):
    """
    Request the desired output state.

    If wlr-randr reports the output is already in that state, no command is
    sent. If the state is unknown, the command is attempted anyway.
    """
    actual_state = get_display_state()

    if actual_state is enabled:
        print(f"[DISPLAY] Already {'ON' if enabled else 'OFF'}; no command needed.")
        return True

    command = DISPLAY_ON_CMD if enabled else DISPLAY_OFF_CMD

    try:
        result = subprocess.run(
            command,
            capture_output=True,
            text=True,
            timeout=10,
        )
    except (OSError, subprocess.SubprocessError) as error:
        print(f"[DISPLAY ERROR] Could not change display state: {error}")
        return False

    if result.returncode != 0:
        print(f"[DISPLAY ERROR] {result.stderr.strip()}")
        return False

    print(f"[DISPLAY] Commanded {'ON' if enabled else 'OFF'}")
    return True


# Main Service

def main():
    print("Initializing display presence service...")

    # Query once at startup. None means the state could not be determined.
    initial_display_state = get_display_state()
    if initial_display_state is True:
        print("[DISPLAY] Initial state: ON")
    elif initial_display_state is False:
        print("[DISPLAY] Initial state: OFF")
    else:
        print("[DISPLAY] Initial state: UNKNOWN")

    # Initialize sensor.
    try:
        i2c = busio.I2C(board.SCL, board.SDA)
        sensor = adafruit_vl53l0x.VL53L0X(i2c)
        sensor.measurement_timing_budget = MEASUREMENT_TIMING_BUDGET_US
    except Exception as error:
        print(f"[SENSOR INIT ERROR] {error}")
        return

    distances = deque(maxlen=MOVING_AVERAGE_WINDOW)

    # This is the service's best-known display state. It starts with the
    # queried state and remains None if startup detection failed.
    is_display_on = initial_display_state

    # Start the absence timer when the service starts. A person detected in
    # the first five samples will reset it before absence can turn the display off.
    last_presence_time = time.monotonic()

    print(
        f"Collecting {MOVING_AVERAGE_WINDOW} sensor samples "
        f"before normal logging..."
    )

    # Gather exactly five valid sensor readings before normal operation.
    while len(distances) < MOVING_AVERAGE_WINDOW:
        try:
            distance_cm = sensor.range / 10.0
            distance_cm = max(
                MIN_VALID_DISTANCE_CM,
                min(distance_cm, MAX_VALID_DISTANCE_CM),
            )
            distances.append(distance_cm)

            print(
                f"[STARTUP] Sample {len(distances)}/"
                f"{MOVING_AVERAGE_WINDOW}: {distance_cm:.1f} cm"
            )

        except OSError as error:
            print(f"[I2C ERROR] {error}")
        except RuntimeError as error:
            print(f"[SENSOR ERROR] {error}")
        except Exception as error:
            print(f"[UNEXPECTED ERROR] {error}")

        if len(distances) < MOVING_AVERAGE_WINDOW:
            time.sleep(POLL_INTERVAL)

    print("Startup sampling complete. Starting presence control and logging.")

    # Process the initial five-sample average immediately. This prevents
    # a person present during startup from being ignored until a later reading.
    average_distance = sum(distances) / len(distances)
    current_time = time.monotonic()

    if average_distance < TURN_ON_DISTANCE_CM:
        last_presence_time = current_time

        if is_display_on is not True:
            if set_display_power(True):
                is_display_on = True

    print(
        f"[STARTUP] Average={average_distance:.1f} cm | "
        f"Display={'ON' if is_display_on is True else 'OFF' if is_display_on is False else 'UNKNOWN'}"
    )

    # Normal monitoring loop.
    while True:
        try:
            distance_cm = sensor.range / 10.0
            distance_cm = max(
                MIN_VALID_DISTANCE_CM,
                min(distance_cm, MAX_VALID_DISTANCE_CM),
            )
            distances.append(distance_cm)

            average_distance = sum(distances) / len(distances)
            current_time = time.monotonic()

            # Person detected: turn on below the ON threshold.
            if average_distance < TURN_ON_DISTANCE_CM:
                last_presence_time = current_time

                if is_display_on is not True:
                    if set_display_power(True):
                        is_display_on = True

            # Clearly absent: turn off only after the timeout.
            elif average_distance > TURN_OFF_DISTANCE_CM:
                absence_duration = current_time - last_presence_time

                if (
                    absence_duration >= ABSENCE_TIMEOUT
                    and is_display_on is not False
                ):
                    if set_display_power(False):
                        is_display_on = False

            # Between the thresholds, keep the current state (hysteresis).
            state_text = (
                "ON" if is_display_on is True
                else "OFF" if is_display_on is False
                else "UNKNOWN"
            )

            print(
                f"Distance={distance_cm:5.1f} cm | "
                f"Average={average_distance:5.1f} cm | "
                f"Display={state_text}"
            )

        except OSError as error:
            print(f"[I2C ERROR] {error}")
        except RuntimeError as error:
            print(f"[SENSOR ERROR] {error}")
        except Exception as error:
            print(f"[UNEXPECTED ERROR] {error}")

        time.sleep(POLL_INTERVAL)


if __name__ == "__main__":
    main()
