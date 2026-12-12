# USB Phone Diagnostics Workbench

Ek Python + Web-based diagnostic workbench jo USB ke through connected Android phones ki **battery health, thermal status, storage, RAM, CPU/SoC, sensors, top processes, aur crash logs (`logcat`)** check karke automatic fault detection aur health score report generate karta hai.

## Features
- **Live USB Device Detection:** ADB aur Fastboot mode mein connected phones ko automatically detect karta hai.
- **Fault Analyzer & Health Score (0–100):** Overheating, battery health failure, low storage, high RAM pressure, bootloop (Fastboot stuck), aur app crashes (`FATAL EXCEPTION` / `ANR`) ko flag karta hai.
- **Hardware & Process Inspector:** SoC/CPU architecture, cores, screen resolution, uptime, detected sensors, aur top CPU/RAM processes dikhata hai.
- **Device Actions & Live Screenshot:** Safe reboot controls (Normal / Recovery / Bootloader), logcat clear, **FRP (Factory Reset Protection) lock check & factory reset**, aur live phone screenshot capture & PNG download.
- **Technician Physical Checklist & Reports:** Manual hardware tests (Touch, Display, Speaker, Mic, Camera, Charging Port) mark karke **Print / PDF** ya **JSON** report export kar sakte hain.
- **Zero External Dependencies:** Sirf Python standard library par chalta hai.

## How to Run
1. Terminal mein run karein:
   ```powershell
   python server.py
   ```
2. Browser mein `http://127.0.0.1:8765` khulega.
3. Phone mein **USB Debugging** ON karke USB cable se connect karein aur **Scan USB** par click karein.
