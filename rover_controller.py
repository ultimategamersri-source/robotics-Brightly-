#!/usr/bin/env python3
"""Manual drive for the rover over USB serial (firmware/rover_motor).

The Arduino stops by itself after 0.8 s of silence, so while moving we send
'K' (keep-alive) every 0.25 s from a background thread.

If the USB link drops (cable, power dip, Arduino reset), this reconnects by
itself instead of crashing, and finds the board on ttyACM*/ttyUSB*.
"""
import glob
import sys
import termios
import threading
import time

import serial

SERIAL_PORT = '/dev/ttyACM0'   # tried first; other ttyACM*/ttyUSB* ports are tried after
BAUD_RATE = 9600
RECONNECT_TRIES = 10           # about 10 s of retrying before giving up
# What a dropped USB link raises (termios.error is the 'Input/output error' you saw)
LINK_ERRORS = (serial.SerialException, OSError, termios.error)

_lock = threading.Lock()
_last_dist = ['(no distances yet: firmware v3 with ultrasonic sensors sends them)']
_moving = threading.Event()
_ser = None                    # current serial.Serial, or None while disconnected


def candidate_ports():
    ports = [SERIAL_PORT]
    for p in sorted(glob.glob('/dev/ttyACM*') + glob.glob('/dev/ttyUSB*')):
        if p not in ports:
            ports.append(p)
    return ports


def open_port(quiet=False):
    """Open the first port that works. Returns serial.Serial or None."""
    for port in candidate_ports():
        try:
            ser = serial.Serial(port, BAUD_RATE, timeout=1)
            time.sleep(2)              # the Uno resets when the port opens
            ser.reset_input_buffer()
            if not quiet:
                print(f"Connected on {port}.")
            return ser
        except LINK_ERRORS:
            continue
    return None


def reconnect():
    """Called after an I/O error. Returns True if the link is back."""
    global _ser
    _moving.clear()                    # the Arduino stopped the motors itself (watchdog / reset)
    try:
        if _ser:
            _ser.close()
    except Exception:
        pass
    _ser = None
    print("  !! Lost the Arduino (USB dropped). Motors are stopped. Reconnecting...")
    for i in range(RECONNECT_TRIES):
        ser = open_port(quiet=True)
        if ser:
            _ser = ser
            print(f"  Reconnected on {ser.port}. Send your command again.")
            return True
        time.sleep(1)
    print("  Could not reconnect. Check the USB cable, then run: dmesg | tail -20")
    return False


def keepalive():
    while True:
        time.sleep(0.25)
        if _moving.is_set():
            with _lock:
                try:
                    if _ser:
                        _ser.write(b'K')
                except LINK_ERRORS:
                    pass               # the main thread notices on the next command


def send_command(cmd):
    with _lock:
        try:
            if _ser is None:
                raise serial.SerialException("not connected")
            _ser.reset_input_buffer()
            _ser.write(cmd.encode())
            if cmd == 'S':
                _moving.clear()
            elif cmd in ('F', 'B', 'L', 'R'):
                _moving.set()
            time.sleep(0.15)
            while _ser.in_waiting:
                line = _ser.readline().decode('utf-8', errors='replace').strip()
                if line.startswith('D '):          # distance stream (v3): shown only by the D command
                    _last_dist[0] = line
                elif line:
                    print(f"  Arduino: {line}")
            return True
        except LINK_ERRORS:
            pass
    reconnect()
    return False


def main():
    global _ser
    print(f"Connecting to Arduino on {SERIAL_PORT}...")
    _ser = open_port()
    if _ser is None:
        print("ERROR: no Arduino found on " + ", ".join(candidate_ports()))
        print("Check the USB cable, then run: ls /dev/ttyACM* /dev/ttyUSB*")
        sys.exit(1)
    threading.Thread(target=keepalive, daemon=True).start()
    print()
    print("Commands: F B L R S = move/stop")
    print("          1-9 = set speed")
    print("          ? = Arduino status   D = distances   + / - = obstacle guard on/off")
    print("          5F 9B 3L = speed+move in one shot")
    print("          Q = quit\n")

    try:
        while True:
            cmd = input("Command: ").strip().upper()

            if cmd == 'Q':
                send_command('S')
                print("Shutting down.")
                break
            elif len(cmd) == 2 and cmd[0] in '123456789' and cmd[1] in 'FBLRS':
                if send_command(cmd[0]):
                    send_command(cmd[1])
            elif cmd in ('F', 'B', 'L', 'R', 'S', '?', '+', '-'):
                send_command(cmd)
            elif cmd == 'D':
                send_command('K')
                d = _last_dist[0].split()
                print("  Distances (cm, -1 = nothing in range): " +
                      (f"front {d[1]}, left {d[2]}, right {d[3]}" if len(d) == 4 else _last_dist[0]))
            elif len(cmd) == 1 and cmd in '123456789':
                send_command(cmd)
            elif cmd == '':
                pass
            else:
                print(f"  Unknown: {cmd}")

    except (KeyboardInterrupt, EOFError):
        send_command('S')
        print("\nStopped.")
    finally:
        try:
            if _ser:
                _ser.close()
        except Exception:
            pass


if __name__ == '__main__':
    main()
