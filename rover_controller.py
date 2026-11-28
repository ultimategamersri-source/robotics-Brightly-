#!/usr/bin/env python3
import serial
import time
import sys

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
    ser.reset_input_buffer()
    ser.write(cmd.encode())
    time.sleep(0.15)
    while ser.in_waiting:
        line = ser.readline().decode('utf-8').strip()
        if line:
            print(f"  Arduino: {line}")

def main():
    ser = connect()
    print("Connected.\n")
    print("Commands: F B L R S = move/stop")
    print("          1-9 = set speed")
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
            elif cmd in ['F','B','L','R','S']:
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
