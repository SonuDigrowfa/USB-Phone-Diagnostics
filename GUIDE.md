# 📱 USB Phone Diagnostics Workbench — Complete Guide

Yeh document poore project ka guide hai: **kya hai, kaise chalate hain, kya features hain, aur FRP (Factory Reset Protection) options kaise kaam karte hain.**

---

## 📋 Table of Contents

1. [Project Kya Hai](#1-project-kya-hai)
2. [File Structure](#2-file-structure)
3. [Kaise Chalate Hain](#3-kaise-chalate-hain)
4. [Features](#4-features)
5. [FRP Options (Factory Reset Protection)](#5-frp-options-factory-reset-protection)
6. [Diagnostics Report Mein Kya Milega](#6-diagnostics-report-mein-kya-milega)
7. [Admin Panel & Shop Accounts](#7-admin-panel--shop-accounts)
8. [Remote Support Sessions](#8-remote-support-sessions)
9. [Firmware Flashing](#9-firmware-flashing)
10. [API Reference](#10-api-reference)
11. [Exe Rebuild Karna (PhoneDiagConnector)](#11-exe-rebuild-karna-phonediagconnectorexe)
12. [Troubleshooting](#12-troubleshooting)

---

## 1. Project Kya Hai

Ek **Python + Web-based diagnostic workbench** jo USB ke through connected Android/iOS phones ki health check karta hai:

- Battery, thermal, storage, RAM, CPU/SoC, sensors, top processes, crash logs
- Automatic fault detection + **Health Score (0–100)**
- **FRP (Factory Reset Protection) check & factory reset**
- Firmware flashing (ADB Sideload / Fastboot)
- Shop-wise SaaS accounts, admin panel, remote support links, PDF/JSON reports

**Zero external dependencies** — sirf Python standard library (iOS ke liye optional `pymobiledevice3`).

---

## 2. File Structure

| File | Kaam |
|------|------|
| `server.py` | Main web server (dashboard + admin panel + APIs), port **8765** |
| `usb_bridge.py` | Local USB bridge for shopkeeper PCs, port **8766** (cloud dashboard se connect hota hai) |
| `wsgi_app.py` | WSGI entrypoint (PythonAnywhere / Gunicorn deployment ke liye) |
| `diagnostics.py` | Core engine — ADB/Fastboot/iOS se device data collect karta hai |
| `database.py` | SQLite DB — users, sessions, reports, firmware catalog |
| `static/index.html` | Shop dashboard UI |
| `static/admin.html` | Admin panel UI |
| `static/login.html` | Login page |
| `static/remote.html` | Remote support session page |
| `static/app.js` / `admin.js` | Frontend logic |
| `static/style.css` | Styling |
| `workbench.db` | SQLite database file (auto-created) |
| `dist/PhoneDiagConnector.exe` | Built USB connector (shopkeeper PCs ke liye) |
| `README.md` | Short overview |
| `GUIDE.md` | **Yeh complete guide** |
---

## 3. Kaise Chalate Hain

### Server (SaaS dashboard)

```powershell
python server.py
```

Browser mein `http://127.0.0.1:8765` khulega.

**Default Admin Login:**
- Username: `admin`
- Password: `Admin@123`

⚠️ Production pe password zaroor change karein.

### USB Bridge (shopkeeper PC)

Agar dashboard cloud pe hosted hai aur phone shop ke PC se connect hai:

```powershell
python usb_bridge.py
```

Ya built exe use karein: `dist\PhoneDiagConnector.exe` (double-click).

Yeh `http://127.0.0.1:8766` par CORS-enabled bridge start karta hai.

### Requirements

- Python 3.10+ (standard library only)
- **ADB** (Android Platform Tools) — battery/OS diagnostics ke liye
- **Fastboot** — bootloader mode devices ke liye
- Optional: `pip install pymobiledevice3` — iPhone/iPad diagnostics ke liye
- Windows recommended (file picker dialog Windows-only hai)

---

## 4. Features

| Feature | Detail |
|---------|--------|
| **Live USB Detection** | ADB, Fastboot, aur iOS devices auto-detect (`Scan USB` button) |
| **Header Status Badges** | "ADB Ready" / "Fastboot Ready" green tabhi hota hai jab tool **actually run karke verify** ho (`adb version` / `fastboot --version`) — sirf file existence check nahi. Version badge par hover (tooltip) karke dikhta hai |
| **Health Score 0–100** | Overheating, battery failure, low storage, high RAM, bootloop, app crashes flag karta hai |
| **Hardware Inspector** | SoC/CPU, cores, resolution, uptime, sensors, top processes |
| **Device Actions** | Reboot (Normal/Recovery/Bootloader), Wake Screen, Open Settings, Battery Usage, About Phone, Clear Crash Logs |
| **FRP Options** | FRP Lock Check + FRP Factory Reset (neeche detail mein) |
| **Live Screenshot** | Phone ki live screen capture + PNG download |
| **Physical Checklist** | Touch, Display, Speaker, Mic, Camera, Charging Port manual tests |
| **Reports** | Print/PDF ya JSON export; DB mein save hota hai |
| **Firmware Flashing** | ADB Sideload (.zip), Fastboot Update (.zip), Fastboot Partition (.img) |
| **Multi-shop SaaS** | Admin panel se shop accounts banao, plans (Trial/Pro/Enterprise), expiry track |
| **Remote Support** | One-time code se customer ka phone remotely dekhna |
---

## 5. FRP Options (Factory Reset Protection)

### FRP kya hai?

**Factory Reset Protection (FRP)** Google ka anti-theft feature hai. Phone par koi Google account sign-in ho, toh factory reset ke baad phone wahi Google email/password maangta hai. Bina credentials ke phone use nahi hota.

### 5.1 FRP Lock Check (button: 🔒 "FRP Lock Check")

**Non-destructive** — sirf status check karta hai, kuch change nahi karta.

| Device Mode | Kya karta hai |
|-------------|---------------|
| **ADB** | `getprop ro.frp.pst` check + `dumpsys account` mein Google accounts dhundhta hai |
| **Fastboot** | Bootloader unlock state report karta hai (`getvar unlocked`) |
| **iOS** | iCloud Activation Lock status report karta hai |

**Results ka matlab:**

| Message | Matlab |
|---------|--------|
| `LOCKED (FRP partition: /dev/block/by-name/persist)` | ✅ FRP active hai — reset ke baad Google account maanga jayega. `/dev/block/by-name/persist` sirf yeh batata hai ki FRP data kis partition mein store hai (zyadatar phones mein yahi hota hai). |
| `Google account found — FRP lock may be active` | Google account linked hai; reset ke baad account maangega |
| `No FRP lock detected` | Koi FRP lock nahi — phone freely reset ho sakta hai |

### 5.2 FRP Factory Reset (button: 🔄 "FRP Factory Reset")

**Destructive** — confirm dialog aata hai, phir yeh 3 steps chalta hai (ADB mode):

| Step | Command | Kaam |
|------|---------|------|
| 1️⃣ | `adb shell content delete --uri content://com.google.android.gms.settings/.accounts` | Google accounts remove |
| 2️⃣ | `adb shell pm clear com.google.android.gms` | Google Play Services data/cache clear |
| 3️⃣ | `adb shell recovery --wipe_data` | Factory wipe /data |

| Device Mode | Behavior |
|-------------|----------|
| **ADB** | Upar wale 3 steps |
| **Fastboot** | `fastboot erase userdata` (shell commands nahi hote fastboot mein) |
| **iOS** | `Diag.erase()` — all content & settings erase |

⚠️ **Dhyan rakhein:**
- FRP Factory Reset **sara data wipe** karta hai — customer se pehle backup karne ka kahein
- Agar phone ki **USB debugging OFF** hai toh ADB commands fail hongi — phone ki screen par jaakar **Settings → Developer Options → USB Debugging ON** karna hoga
- Reset ke baad phone phir bhi Google account maang sakta hai — customer ko apna naya Google account sign-in karna hoga

### 5.3 Data Loss Kya Hoga? (Step-wise)

**Naya option: "FRP Remove Lock (No Data Loss)"** — sirf lock hatana ho bina data loss ke:

| Step | Command | Data Par Asar |
|------|---------|---------------|
| 1️⃣ Account delete | `content delete --uri ...gms.settings/.accounts` | Sirf Google account link hat-ta hai — photos/apps/contacts safe |
| 2️⃣ GMS clear | `pm clear com.google.android.gms` | Sirf Google Play Services ka cache/settings clear — personal data safe |
| 3️⃣ Screen lock clear | `locksettings clear` | PIN/pattern/password hat-ta hai — data safe. Agar current PIN app mein enter karein toh `locksettings clear --old <PIN>` chalta hai (Xiaomi/Samsung jaise OEM skins par zyada reliable) |
| 4️⃣ Lock key files delete | `rm /data/system/locksettings.db`, `password.key`, `access_control.key`, `gatekeeper.password.key`, `gatekeeper.pattern.key`, `gesture.key` | **PIN unknown ho toh yeh fallback** — lock credentials ki files directly delete hoti hain, koi password nahi chahiye (`locksettings.db` Android 9+ par use hota hai) |
| 5️⃣ Fingerprints remove | `rm /data/system/users/0/fpdata` (+ settings file) | Fingerprint data delete (root/permission na ho toh skip — soft fail) |
| 6️⃣ Fallback PIN | `locksettings set-pin 1234` | Agar OEM skin (Infinix XOS, MIUI etc.) `locksettings clear` ko silently ignore kare, toh **known fallback PIN 1234 set** ho jata hai — customer PIN 1234 se unlock kar sakta hai, baad mein Settings > Security se change kar le |
| 7️⃣ Auto-reboot | `adb reboot` | Sabse **last mein** phone ko reboot kiya jata hai taaki fallback PIN bhi apply ho — warna purana lock screen dikhta rehta hai |

💡 **Smart candidate chain:** Lock clear ke liye app multiple syntaxes try karta hai — `locksettings clear --old <aapka PIN>` (agar PIN box mein diya ho), phir common default PINs (`1234`, `0000`, `1111`, `2580`), phir plain `clear`, phir `set-pin 1234` / `set-pin --credential 1234`. Har attempt `frp_debug.log` mein log hota hai; pehla **clean success** jeet-ta hai (rc=0 + no Error/Exception + no "didn't match" in output). Galat PIN guesses se data wipe nahi hota — bas mismatch log hota hai.

Isme **koi factory wipe nahi** hota — photos, apps, contacts, files sab safe rehte hain. Reset ke baad phone naya Google account maangega aur screen lock set karne ko kahega.

💡 **Tip:** Lock button ke baad app se **current PIN poocha jayega** — **khaali chhod sakte hain agar PIN pata nahi** (FRP case mein aksil yahi hota hai). Bina PIN ke lock key files delete wala method chalega. Action ke end mein phone **khud reboot** hota hai taaki change apply ho.

### Brand-specific FRP tips (action result mein automatically dikhte hain):

| Brand | Tip |
|-------|-----|
| **Infinix (XOS)** | Lock phir bhi dikhe toh Developer Options mein **'USB debugging (Security settings)' ON** karein aur FRP Remove Lock dobara chalayein — XOS yeh toggle OFF hone par settings changes silently ignore karta hai |
| **Xiaomi (MIUI)** | Wahi tip — 'USB debugging (Security settings)' ON karke retry karein |
| **Samsung (One UI)** | Lock persist kare toh Recovery mode se **wipe cache partition** (Vol Up + Power) — user data safe rehta hai |

**Full reset variant: "FRP Factory Reset"** — yeh upar wale 2 steps ke saath step 3 bhi karta hai:

| Step | Command | Data Par Asar |
|------|---------|---------------|
| 3️⃣ Factory wipe | `recovery --wipe_data` | ⚠️ SARA DATA DELETE — photos, videos, apps, contacts, SMS sab |

**Short mein:**
- **FRP Remove Lock (No Data Loss)** = sirf lock hat-ta hai, data safe ✅
- **FRP Factory Reset** = lock hat-ta hai **aur** sara data bhi delete hota hai (full factory reset)

### 5.4 Phone Ko Kis Mode Mein Rakhna Hai?

| Mode | Phone Kaise Tayyar Karein | Kya Chalega |
|------|---------------------------|-------------|
| **ADB (sabse best)** | Phone normal ON + **Settings → Developer Options → USB Debugging ON** + USB cable + phone screen par **"Allow USB debugging?"** popup mein **Allow** tap | Poora 3-step flow |
| **Fastboot** | Phone ko **Volume Down + Power** hold karke bootloader mode mein le jayein (ya app ka "Reboot Bootloader" button), phir USB cable se connect | Sirf `fastboot erase userdata` — Google account remove nahi hota is mode mein, reset ke baad phone Google account maangega |
| **iOS (iPhone)** | Normal ON + USB cable + screen par **"Trust This Computer?"** → **Trust** tap | Erase all content & settings |

**Developer Options kaise kholein:** Settings → About Phone → **"Build Number" par 7 baar tap karein** → wapas Settings mein Developer Options mil jayega.

**Simplest tarika:** Phone normal on rakhein, USB Debugging ON karein, cable se PC se connect karein — ADB mode mein sab kuch automatically chalega.

---

## 6. Diagnostics Report Mein Kya Milega

`Run Diagnostics` se yeh sab collect hota hai:

- **Device:** serial, mode, brand, model, Android version, security patch, build ID, bootloader state, uptime
- **Hardware:** SoC, CPU ABI, cores, screen resolution/density, user apps count
- **Battery:** level, health, temperature, voltage, technology, charge counter, power source
- **Storage:** total/used/free GB, used %
- **Memory (RAM):** total/available GB, used %
- **Connectivity:** Wi-Fi, Bluetooth, SIM state
- **Sensors:** top 20 detected sensors
- **Top Processes:** top 10 CPU/RAM processes
- **Software Logs:** last 250 error logs, FATAL EXCEPTION & ANR counts
- **Health Score + Issues:** har issue ka severity (critical/warning/info), detail, aur recommendation
- **Hardware Health grid:** Battery, Thermal, Storage, RAM, Sensors, SIM/Modem, OS Stability — Pass/Warning/Fault

---

## 7. Admin Panel & Shop Accounts

`/admin` page par login (admin role se):

- **Shop accounts banao:** Shop ID, password, shop name, owner name, phone, plan (Trial/Pro/Enterprise), duration days
- **Manage:** suspend/activate, plan change, expiry extend (+days), password reset, delete
- **Scan counts:** har shop ke diagnostics count
- **Firmware catalog:** brand, model, version, flash mode, partition, download URL, size, notes — add/edit/delete

---

## 8. Remote Support Sessions

1. Shop dashboard se **Remote Support** code generate karo (8-character code, 60 min valid)
2. Customer ko code do — woh `remote.html` page kholta hai
3. Customer apne PC par USB bridge chalata hai (`PhoneDiagConnector.exe`)
4. Us PC ka phone session mein device + report upload hota hai
5. Shop owner dashboard se remotely status/report dekh sakta hai

---

## 9. Firmware Flashing

Teen modes supported hain:

| Mode | File Type | Command |
|------|-----------|---------|
| **ADB Sideload** | `.zip` | `adb sideload <file>` |
| **Fastboot Update** | `.zip` | `fastboot update <file>` |
| **Fastboot Partition** | `.img` | `fastboot flash <partition> <file>` |

**Allowed partitions:** `boot`, `init_boot`, `recovery`, `vbmeta`, `dtbo`, `super`, `system`, `vendor`, `vendor_boot`, `userdata`, `radio`, `bootloader`

Flash job **async** chalta hai — live logs stream hote hain (`/flash-status?job_id=...` se).

⚠️ Flash se pehle phone ka backup lein — galat firmware phone ko brick kar sakti hai.

---

## 10. API Reference

### Main Server (`server.py`, port 8765)

| Method | Endpoint | Auth | Kaam |
|--------|----------|------|------|
| GET | `/api/auth/me` | — | Current user info |
| POST | `/api/auth/login` | — | Login (username/password) |
| POST | `/api/auth/logout` | — | Logout |
| GET | `/api/status` | ✅ | Environment status (ADB/Fastboot/iOS available?) |
| GET | `/api/devices` | ✅ | Connected USB devices list |
| POST | `/api/diagnose` | ✅ | Full diagnostics run (`serial`, `mode`) |
| POST | `/api/action` | ✅ | Device action (`serial`, `mode`, `action`) |
| GET | `/api/screenshot` | ✅ | Live PNG screenshot (`?serial=`) |
| POST | `/api/reports` | ✅ | Save report |
| GET | `/api/reports` | ✅ | List recent reports |
| GET/POST/PATCH/DELETE | `/api/admin/shops` | Admin | Shop CRUD |
| POST | `/api/remote/create` | ✅ | New remote support code |
| GET | `/api/remote/info` | — | Session info by code (`?code=`) |
| GET | `/api/remote/status` | ✅ | Session status |
| POST | `/api/remote/upload` | — | Device/report upload by code |
| POST | `/api/remote/close` | — | Close session |
| GET | `/api/download-connector` | — | Download PhoneDiagConnector.exe |

### USB Bridge (`usb_bridge.py`, port 8766, CORS-enabled)

| Method | Endpoint | Kaam |
|--------|----------|------|
| GET | `/status` | Bridge + environment status |
| GET | `/devices` | Connected devices |
| GET | `/screenshot?serial=` | Live screenshot PNG |
| GET | `/flash-status?job_id=` | Flash job progress |
| GET | `/pick-firmware` | Windows file picker dialog |
| GET | `/frp-debug` | **FRP action debug logs** — har ADB command ka rc/output/error yahan dikhta hai |
| POST | `/diagnose` | Run diagnostics |
| POST | `/action` | Device action |
| POST | `/flash` | Start firmware flash |

### Device Actions (`/api/action` ka `action` field)

| Action | ADB | Fastboot | iOS |
|--------|-----|----------|-----|
| `reboot_normal` | ✅ | ✅ | ✅ |
| `reboot_recovery` | ✅ | — | — |
| `reboot_bootloader` | ✅ | ✅ | — |
| `clear_logcat` | ✅ | — | — |
| `wake_screen` | ✅ | — | — |
| `open_settings` | ✅ | — | — |
| `open_battery_settings` | ✅ | — | — |
| `open_device_info` | ✅ | — | — |
| `frp_check` | ✅ | ✅ | ✅ |
| `frp_factory_reset` | ✅ | ✅ | ✅ |

---

## 11. Exe Rebuild Karna (PhoneDiagConnector.exe)

⚠️ **Zaroori niyam:** `diagnostics.py`, `usb_bridge.py`, ya `database.py` change karne ke baad exe rebuild karna zaroori hai — warna purana exe purana code chalayega!

```powershell
cd C:\Users\sonun\Desktop\FRP
python -m pip install pyinstaller   # ek baar
python -m PyInstaller --onefile --name PhoneDiagConnector --distpath dist --workpath build --specpath build usb_bridge.py
```

Nayi exe `dist\PhoneDiagConnector.exe` mein milegi. Dashboard se bhi download ho sakti hai: `/api/download-connector`.

**Faster testing ke liye** exe ke bajaye seedha script chalayein:

```powershell
python usb_bridge.py
```

---

## 12. Troubleshooting

| Problem | Solution |
|---------|----------|
| "Unsupported action: ..." aata hai | **Purana exe chal rahe ho** — rebuild karo ya `python usb_bridge.py` use karo |
| Koi device detect nahi ho raha | USB cable (data cable!), phone mein USB mode = File Transfer (MTP), USB Debugging ON |
| "device not found" | Phone connect nahi — `adb devices` se check karein; authorize prompt accept karein |
| Screenshot fail (ADB) | Screenshot ke liye ADB mode zaroori hai; iOS ke liye `pymobiledevice3` install chahiye |
| FRP check fastboot mode mein limited info deta hai | Normal hai — detailed FRP check ke liye phone reboot karke ADB mode (USB debugging ON) use karein |
| Port 8766 already in use | Purana bridge/connector band karein (Task Manager → PhoneDiagConnector.exe) |
| Login fail: "Subscription expired" | Admin panel se shop ki expiry extend karein |
| Reports save nahi ho rahe | `workbench.db` file ka permission check karein (folder read-write hona chahiye) |
| iOS device list nahi ho raha | `pip install pymobiledevice3`; iPhone par **Trust** tap karein |

---

## 🚀 Quick Start Checklist

1. ☐ `python server.py` chalayein → browser khulega
2. ☐ Admin login: `admin` / `Admin@123`
3. ☐ Admin panel se shop account banayein
4. ☐ Shop login → **Scan USB** → device select → **Run Diagnostics**
5. ☐ FRP tools try karein: **FRP Lock Check** → **FRP Factory Reset** (agar zaroorat ho)
6. ☐ Report export karein: Print/PDF ya JSON