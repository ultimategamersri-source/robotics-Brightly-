#!/bin/bash
# Runs the REAL Arduino sketch (firmware/rover_motor) on this computer with a fake Arduino layer
# (fake clock, serial, servos, ultrasonic echoes) and checks the safety rules. Prints "ALL OK".
set -e
cd "$(dirname "$0")"
g++ -std=c++14 -Wall -Wno-unused-variable -I. -o /tmp/test_rover_motor test_rover_motor.cpp
/tmp/test_rover_motor
