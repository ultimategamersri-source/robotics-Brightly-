#!/usr/bin/env python3
import serial
import time
import sys
import threading

# The Arduino (firmware/rover_motor) stops by itself after 0.8 s of silence,
# so while moving we send 'K' (keep-alive) every 0.25 s from a background thread.
_lock = threading.Lock()
_moving = threading.Event()

def keepalive(ser):
    while True:
        time.sleep(0.25)
        if _moving.is_set():
            with _lock:
                ser.write(b'K')

SERIAL_PORT = '/dev/ttyACM0'
BAUD_RATE = 9600

def connect():
    print(f"Connecting to Arduino on {SERIAL_PORT}...")
    try:
        ser = serial.Serial(SERIAL_PORT, BAUD_RATE, timeout=1)
        time.sleep(2)
        ser.reset_input_buffer()
        return ser
    except serial.SerialException as e:
        print(f"ERROR: {e}")
        sys.exit(1)

def send_command(ser, cmd):
    with _lock:
        ser.reset_input_buffer()
        ser.write(cmd.encode())
        if cmd == 'S':
            _moving.clear()
        elif cmd in ('F', 'B', 'L', 'R'):
            _moving.set()
        time.sleep(0.15)
        while ser.in_waiting:
            line = ser.readline().decode('utf-8', errors='replace').strip()
            if line:
                print(f"  Arduino: {line}")

def main():
    ser = connect()
    threading.Thread(target=keepalive, args=(ser,), daemon=True).start()
    print("Connected.\n")
    print("Commands: F B L R S = move/stop")
    print("          1-9 = set speed")
    print("          ? = Arduino status")
    print("          5F 9B 3L = speed+move in one shot")
    print("          Q = quit\n")

    try:
        while True:
            cmd = input("Command: ").strip().upper()

            if cmd == 'Q':
                send_command(ser, 'S')
                print("Shutting down.")
                break
            elif len(cmd) == 2 and cmd[0] in '123456789' and cmd[1] in ['F','B','L','R','S']:
                send_command(ser, cmd[0])
                send_command(ser, cmd[1])
            elif cmd in ['F','B','L','R','S','?']:
                send_command(ser, cmd)
            elif len(cmd) == 1 and cmd in '123456789':
                send_command(ser, cmd)
            elif cmd == '':
                pass
            else:
                print(f"  Unknown: {cmd}")

    except KeyboardInterrupt:
        send_command(ser, 'S')
        print("\nStopped.")
    finally:
        ser.close()

if __name__ == '__main__':
    main()
