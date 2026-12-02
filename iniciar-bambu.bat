@echo off
title Ponte Bambu Lab -> OBS
cd /d "%~dp0"
python -c "import paho.mqtt.client" 2>nul || python -m pip install paho-mqtt
python bambu_bridge.py
pause
