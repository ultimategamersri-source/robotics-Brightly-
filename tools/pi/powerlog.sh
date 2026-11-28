#!/bin/bash
# Logs the Pi's power and heat every 5 s to ~/power_log.txt, flushed to disk each time, so after a
# sudden shutdown the last lines show what it looked like just before.
#   start:  nohup bash ~/powerlog.sh >/dev/null 2>&1 &
#   read :  tail -20 ~/power_log.txt
# throttled=0x0 is perfect. Bit 0x1 = under-voltage NOW, 0x4 = throttled NOW,
# 0x10000 / 0x40000 = it happened at some point since boot.
LOG="$HOME/power_log.txt"
echo "=== logging started $(date '+%F %T') ===" >> "$LOG"
while true; do
  echo "$(date '+%F %T') $(vcgencmd get_throttled) $(vcgencmd measure_temp) core=$(vcgencmd measure_volts core | cut -d= -f2) load=$(cut -d' ' -f1 /proc/loadavg)" >> "$LOG"
  sync "$LOG" 2>/dev/null || sync
  sleep 5
done
