#!/usr/bin/env python3
"""
test_distance.py

Hardware test for the VL53L0X Time-of-Flight distance sensor.

Purpose:
- Verify I2C communication.
- Verify continuous distance measurements.
- Verify millimeter-to-centimeter conversion.
- Verify handling of invalid measurements.
- Verify error handling for sensor read failures.

Expected Result:
- Continuous distance measurements are displayed.
- Invalid measurements are detected and ignored.
- No application crashes occur.
- Sensor read errors are handled gracefully.
"""

import sys
import time
import board
import busio
import adafruit_vl53l0x

# Measurement interval in seconds
READ_INTERVAL = 0.5


def main():
    print("=== VL53L0X Distance Sensor Test ===")
    print()

    print("Test Objective:")
    print("- Verify I2C communication")
    print("- Verify distance measurements")
    print("- Verify invalid measurement handling")
    print("- Verify error handling")
    print()

    print("Expected Configuration:")
    print("- I2C address: 0x29")
    print("- Update interval: 500 ms")
    print("- Distance output: centimeters")
    print()

    samples = 0
    successful_reads = 0
    failed_reads = 0

    try:
        print("Initializing VL53L0X...")

        # Initialize I2C bus
        # SDA = GPIO2 (Pin 3)
        # SCL = GPIO3 (Pin 5)
        i2c = busio.I2C(board.SCL, board.SDA)

        # Initialize sensor (default I2C address: 0x29)
        sensor = adafruit_vl53l0x.VL53L0X(i2c)

        print("PASS: VL53L0X detected.")
        print("Starting distance measurement...")
        print("(CTRL+C to stop)\n")

        while True:
            samples += 1

            try:
                # Read distance in millimeters
                distance_mm = sensor.range

                # Ignore invalid measurements
                if distance_mm <= 0:
                    failed_reads += 1
                    print("[WARNING] Invalid measurement received")
                    time.sleep(READ_INTERVAL)
                    continue

                # Convert to centimeters
                distance_cm = distance_mm / 10.0

                successful_reads += 1

                timestamp = time.strftime("%H:%M:%S")

                print(
                    f"[{timestamp}] "
                    f"RAW={distance_mm:4d} mm | "
                    f"{distance_cm:5.1f} cm"
                )

            except (OSError, RuntimeError) as error:
                failed_reads += 1
                print(f"[SENSOR ERROR] {error}")

            time.sleep(READ_INTERVAL)

    except KeyboardInterrupt:
        success_rate = (
            (successful_reads / samples) * 100
            if samples > 0 else 0
        )

        print("\n=== Test Summary ===")
        print(f"Total Samples:     {samples}")
        print(f"Successful Reads:  {successful_reads}")
        print(f"Failed Reads:      {failed_reads}")
        print(f"Success Rate:      {success_rate:.2f}%")

        overall_pass = successful_reads > 0

        print(
            f"Overall Result: "
            f"{'PASS' if overall_pass else 'FAIL'}"
        )

        sys.exit(0 if overall_pass else 1)

    except Exception as error:
        print(f"\nFAIL: Initialization failed: {error}")

        print("\n=== Test Summary ===")
        print("Overall Result: FAIL")

        sys.exit(1)


if __name__ == "__main__":
    main()
