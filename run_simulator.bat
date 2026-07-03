@echo off
echo Starting QueuePilot AI Worker Simulator...
call .\venv\Scripts\activate
python app/worker_simulator.py
pause
