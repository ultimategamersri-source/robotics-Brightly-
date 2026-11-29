# tools/pi

* `install.sh`: installs or updates everything into the Pi's home folder from an unpacked copy of this
  repo (backups in `~/brightly_backup/<time>/`; data and logs untouched). See the README for the one-block command.
* `voice_test.py`: installed as `~/brightly_voice_test.py`; measures Piper (old way vs kept loaded) and eSpeak.
* `powerlog.sh`: logs throttling/temperature every 5 s to `~/power_log.txt` (to catch sudden shutdowns).
* `patch_*.py`: the step-by-step patches used in session 2. **Superseded**: `rover_brain.py` in the repo
  already contains them all; use `install.sh` instead.
