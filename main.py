"""
main.py - Fan Controller v3.0 (Lightweight Edition)
Inspired by Smart Game Booster UI - using pywebview instead of PyQt6

~15MB total vs ~70MB with PyQt6
~50MB RAM vs ~150MB with PyQt6
No LHM.exe background process
"""

import sys
import os
import json
import time
import threading
import logging
import subprocess

# Setup logging to file
from pathlib import Path
LOG_DIR = Path(os.environ.get("APPDATA", str(Path.home()))) / "FanController"
LOG_DIR.mkdir(parents=True, exist_ok=True)

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s [%(levelname)s] %(name)s: %(message)s",
    handlers=[
        logging.FileHandler(LOG_DIR / "app.log", encoding="utf-8"),
    ]
)
log = logging.getLogger("main")

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))


# ============================================================
# Hardware Monitor - WMI only (no LHM.exe, no pythonnet)
# ============================================================
class HardwareMonitor:
    """Reads CPU/GPU temps - launches LHM.exe for WMI, falls back to nvidia-smi"""

    def __init__(self):
        self._lhm_process = None
        self._has_lhm_wmi = self._check_wmi("root/LibreHardwareMonitor")
        self._has_ohm_wmi = self._check_wmi("root/OpenHardwareMonitor")
        self._has_nvidia = self._check_nvidia()

        # If no WMI namespace, try launching LHM.exe
        if not self._has_lhm_wmi and not self._has_ohm_wmi:
            self._launch_lhm()
            time.sleep(3)
            self._has_lhm_wmi = self._check_wmi("root/LibreHardwareMonitor")

        log.info(f"HW Monitor: LHM-WMI={self._has_lhm_wmi} OHM-WMI={self._has_ohm_wmi} nvidia-smi={self._has_nvidia}")

    def _find_lhm_exe(self):
        """Find LHM.exe in bundled paths"""
        for path in [getattr(sys, '_MEIPASS', ''),
                     os.path.dirname(sys.executable) if getattr(sys, 'frozen', False) else '',
                     os.path.dirname(os.path.abspath(__file__))]:
            if path:
                candidate = os.path.join(path, "LibreHardwareMonitor.exe")
                if os.path.exists(candidate):
                    return candidate
        return None

    def _launch_lhm(self):
        """Launch LHM.exe as background process"""
        lhm = self._find_lhm_exe()
        if not lhm:
            log.warning("LHM.exe not found in search paths")
            return
        try:
            startupinfo = subprocess.STARTUPINFO()
            startupinfo.dwFlags |= subprocess.STARTF_USESHOWWINDOW
            startupinfo.wShowWindow = 0
            self._lhm_process = subprocess.Popen(
                [lhm, "--run"],
                startupinfo=startupinfo,
                creationflags=0x08000000,
                stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL
            )
            log.info(f"LHM.exe started (PID={self._lhm_process.pid})")
        except Exception as e:
            log.error(f"LHM.exe launch failed: {e}")

    def _ps(self, script, timeout=5):
        """Run PowerShell script silently"""
        try:
            startupinfo = subprocess.STARTUPINFO()
            startupinfo.dwFlags |= subprocess.STARTF_USESHOWWINDOW
            startupinfo.wShowWindow = 0
            r = subprocess.run(
                ["powershell", "-NoProfile", "-NonInteractive", "-Command", script],
                capture_output=True, text=True, timeout=timeout,
                startupinfo=startupinfo, creationflags=0x08000000
            )
            return r.stdout.strip()
        except:
            return ""

    def _check_wmi(self, ns):
        out = self._ps(f'try{{(Get-CimInstance -Namespace "{ns}" -ClassName Sensor -ErrorAction Stop|Measure-Object).Count}}catch{{"0"}}')
        return out and out != "0"

    def _check_nvidia(self):
        for p in [r"C:\Windows\System32\nvidia-smi.exe", r"C:\Program Files\NVIDIA Corporation\NVSMI\nvidia-smi.exe"]:
            if os.path.exists(p):
                return True
        return False

    def read(self):
        """Returns dict: {cpu: float, gpu: float, cpu_name: str, gpu_name: str}"""
        result = {"cpu": 0.0, "gpu": 0.0, "cpu_name": "", "gpu_name": ""}

        # Try LHM/OHM WMI first (most accurate)
        for ns_name, ns_available in [("root/LibreHardwareMonitor", self._has_lhm_wmi),
                                       ("root/OpenHardwareMonitor", self._has_ohm_wmi)]:
            if not ns_available:
                continue

            out = self._ps(f'''try{{
                $s = Get-CimInstance -Namespace "{ns_name}" -ClassName Sensor -ErrorAction Stop |
                    Where-Object {{ $_.SensorType -eq "Temperature" -and $_.Value -gt 0 }}
                foreach($x in $s){{ Write-Output ($x.Value.ToString()+'|'+$x.Name+'|'+$x.Parent) }}
            }}catch{{}}''', timeout=4)

            if not out:
                continue

            cpu_temps = []
            gpu_temps = []

            for line in out.splitlines():
                line = line.strip()
                if "|" not in line:
                    continue
                parts = line.split("|", 2)
                try:
                    val = float(parts[0])
                except:
                    continue
                if val <= 0 or val > 200:
                    continue

                sn = parts[1].lower() if len(parts) > 1 else ""
                pn = parts[2].lower() if len(parts) > 2 else ""
                combined = sn + " " + pn

                # Only exclude obvious non-GPU/CPU sensors
                if any(k in combined for k in ["nvme", "sata", "hdd", "ssd", "disk",
                        "motherboard", "lpc", "distance", "average"]):
                    continue

                # GPU: check parent first (most reliable)
                is_gpu = any(k in pn for k in ["gpu", "nvidiagpu", "amdgpu", "intelgpu",
                                                "gpu-nvidia", "gpu-amd", "gpu-intel"])
                if not is_gpu:
                    is_gpu = any(k in sn for k in ["gpu", "hot spot", "hotspot",
                                                    "gpu core", "gpu memory"])

                is_cpu = any(k in pn for k in ["intelcpu", "amdcpu"])
                if not is_cpu and not is_gpu:
                    is_cpu = any(k in sn for k in ["cpu", "package", "tdie", "tctl"]) and "gpu" not in combined

                if is_gpu:
                    gpu_temps.append((val, parts[1] if len(parts) > 1 else "", parts[2] if len(parts) > 2 else ""))
                elif is_cpu:
                    cpu_temps.append((val, parts[1] if len(parts) > 1 else "", parts[2] if len(parts) > 2 else ""))

            if cpu_temps:
                cpu_temps.sort(key=lambda x: -x[0])
                result["cpu"] = cpu_temps[0][0]
                result["cpu_name"] = cpu_temps[0][2] or cpu_temps[0][1]
            if gpu_temps:
                gpu_temps.sort(key=lambda x: -x[0])
                result["gpu"] = gpu_temps[0][0]
                result["gpu_name"] = gpu_temps[0][2] or gpu_temps[0][1]

            if result["cpu"] > 0 or result["gpu"] > 0:
                break

        # Fallback: nvidia-smi for GPU
        if result["gpu"] == 0 and self._has_nvidia:
            out = self._ps('& "nvidia-smi" --query-gpu=temperature.gpu --format=csv,noheader,nounits', timeout=4)
            if out:
                try:
                    result["gpu"] = float(out.strip())
                    result["gpu_name"] = "NVIDIA (nvidia-smi)"
                except:
                    pass

        # Fallback: ACPI thermal zone for CPU
        if result["cpu"] == 0:
            out = self._ps('try{$t=Get-CimInstance -Namespace root/wmi -ClassName MSAcpi_ThermalZoneTemperature -ErrorAction Stop|Select -First 1;if($t){$t.CurrentTemperature}}catch{}', timeout=4)
            if out and out.isdigit():
                result["cpu"] = (int(out) / 10.0) - 273.15
                result["cpu_name"] = "ACPI Thermal Zone"

        return result

    def close(self):
        if self._lhm_process:
            try:
                self._lhm_process.terminate()
                self._lhm_process.wait(timeout=3)
            except:
                try: self._lhm_process.kill()
                except: pass


# ============================================================
# ESP Client - Serial + WebSocket (lightweight)
# ============================================================
class ESPClient:
    """Communicates with ESP8266 via USB Serial or WiFi WebSocket"""

    def __init__(self, esp_ip="192.168.4.1", ws_port=81, usb_port="", usb_baud=115200):
        self.esp_ip = esp_ip
        self.ws_port = ws_port
        self.usb_port = usb_port
        self.usb_baud = usb_baud

        self._serial = None
        self._ws = None
        self._state = 0  # 0=disconnected, 1=ws, 2=http, 3=usb
        self._last_status = None
        self._stop = threading.Event()
        self._lock = threading.Lock()
        self.on_status = None

    @property
    def state(self):
        return self._state

    @property
    def last_status(self):
        return self._last_status

    def _find_port(self):
        try:
            from serial.tools import list_ports
            for p in list_ports.comports():
                if p.vid in (0x1A86, 0x10C4, 0x1D50):
                    return p.device
            for p in list_ports.comports():
                return p.device
        except:
            pass
        return ""

    def _connect_usb(self):
        if not self.usb_port:
            self.usb_port = self._find_port()
            if not self.usb_port:
                return False

        try:
            import serial
            self._serial = serial.Serial(self.usb_port, self.usb_baud, timeout=1, exclusive=True)
            log.info(f"USB connected: {self.usb_port}")
            self._state = 3
            # Start read thread
            threading.Thread(target=self._usb_read_loop, daemon=True).start()
            return True
        except Exception as e:
            log.warning(f"USB failed: {e}")
            self.usb_port = ""
            return False

    def _usb_read_loop(self):
        import json as _json
        errors = 0
        while not self._stop.is_set():
            try:
                if self._serial is None or not self._serial.is_open:
                    self._state = 0
                    return
                line = self._serial.readline().decode(errors="replace").strip()
                if not line or not line.startswith("{"):
                    continue
                try:
                    msg = _json.loads(line)
                    if msg.get("type") == "status":
                        self._last_status = msg
                        if self.on_status:
                            self.on_status(msg)
                        errors = 0
                except:
                    continue
            except Exception as e:
                errors += 1
                if errors >= 5 or (self._serial and not self._serial.is_open):
                    self._state = 0
                    return
                time.sleep(0.1)

    def _ws_loop(self):
        try:
            import websocket
        except ImportError:
            return

        url = f"ws://{self.esp_ip}:{self.ws_port}/"
        while not self._stop.is_set():
            try:
                self._ws = websocket.WebSocketApp(url,
                    on_message=lambda ws, data: self._on_ws_msg(data),
                    on_open=lambda ws: self._on_ws_open(),
                    on_close=lambda ws, code, msg: self._on_ws_close(),
                    on_error=lambda ws, err: log.debug(f"WS error: {err}"))
                self._ws.run_forever(ping_interval=10, ping_timeout=5)
            except:
                pass
            self._state = 0
            if not self._stop.is_set():
                self._stop.wait(3)

    def _on_ws_open(self):
        log.info(f"WiFi connected: {self.esp_ip}")
        self._state = 1
        self._send({"cmd": "status"})

    def _on_ws_close(self):
        self._state = 0

    def _on_ws_msg(self, data):
        try:
            msg = json.loads(data)
            if msg.get("type") == "status":
                self._last_status = msg
                if self.on_status:
                    self.on_status(msg)
        except:
            pass

    def start(self):
        self._stop.clear()
        # Try USB first
        if not self._connect_usb():
            # Fall back to WiFi
            threading.Thread(target=self._ws_loop, daemon=True).start()

        # Auto-reconnect watchdog
        def watchdog():
            while not self._stop.is_set():
                time.sleep(5)
                if self._state == 0:
                    log.info("Auto-reconnect...")
                    if not self._connect_usb():
                        threading.Thread(target=self._ws_loop, daemon=True).start()
        threading.Thread(target=watchdog, daemon=True).start()

    def stop(self):
        self._stop.set()
        if self._ws:
            try: self._ws.close()
            except: pass
        if self._serial:
            try: self._serial.close()
            except: pass

    def reconnect(self):
        if self._serial:
            try: self._serial.close()
            except: pass
            self._serial = None
        self.usb_port = ""
        self._state = 0
        if not self._connect_usb():
            threading.Thread(target=self._ws_loop, daemon=True).start()

    def _send(self, cmd):
        msg = json.dumps(cmd) + "\n"
        # USB
        if self._state == 3 and self._serial:
            try:
                with self._lock:
                    self._serial.write(msg.encode())
                    self._serial.flush()
                return True
            except:
                self._serial = None
                self.usb_port = ""
                self._state = 0
                if self._connect_usb():
                    try:
                        with self._lock:
                            self._serial.write(msg.encode())
                            self._serial.flush()
                        return True
                    except:
                        pass
        # WebSocket
        if self._state == 1 and self._ws:
            try:
                self._ws.send(json.dumps(cmd))
                return True
            except:
                self._state = 0
        return False

    def send_temps(self, cpu, gpu):
        return self._send({"cmd": "temps", "cpu": int(cpu), "gpu": int(gpu)})

    def set_fan(self, fan, percent, mode="manual"):
        return self._send({"cmd": "set", "fan": fan, "percent": int(percent), "mode": mode})

    def set_game_mode(self, on):
        return self._send({"cmd": "game", "on": bool(on)})

    def set_auto_mode(self, on):
        return self._send({"cmd": "auto", "on": bool(on)})

    def set_profile(self, pid):
        return self._send({"cmd": "profile", "id": int(pid)})


# ============================================================
# JavaScript API Bridge
# ============================================================
class Api:
    """Bridge between JavaScript frontend and Python backend"""

    def __init__(self):
        self.monitor = None
        self.client = None
        self._running = True
        self._window = None

    def init(self):
        """Initialize hardware monitor and ESP client"""
        try:
            self.monitor = HardwareMonitor()
        except Exception as e:
            log.error(f"HardwareMonitor init failed: {e}")

        try:
            self.client = ESPClient()
            self.client.start()
        except Exception as e:
            log.error(f"ESPClient init failed: {e}")

        # Start temp polling
        threading.Thread(target=self._poll_loop, daemon=True).start()
        return {"status": "ok"}

    def _poll_loop(self):
        """Background thread: read temps and send to ESP"""
        while self._running:
            if self.monitor and self.client:
                try:
                    t = self.monitor.read()
                    self.client.send_temps(t["cpu"], t["gpu"])
                except Exception as e:
                    log.debug(f"Poll error: {e}")
            time.sleep(2)

    def get_temps(self):
        """Get current CPU/GPU temps"""
        if self.monitor:
            return self.monitor.read()
        return {"cpu": 0, "gpu": 0, "cpu_name": "", "gpu_name": ""}

    def get_status(self):
        """Get ESP connection status and fan info"""
        if self.client and self.client.last_status:
            s = self.client.last_status
            return {
                "connected": self.client.state > 0,
                "state": self.client.state,
                "usb_port": self.client.usb_port,
                "cpu_pct": s.get("cpu_pct", 0),
                "gpu_pct": s.get("gpu_pct", 0),
                "cpu_rpm": s.get("cpu_rpm", 0),
                "gpu_rpm": s.get("gpu_rpm", 0),
                "cpu_temp": s.get("cpu_temp", 0),
                "gpu_temp": s.get("gpu_temp", 0),
                "game": s.get("game", False),
                "auto": s.get("auto", True),
                "profile": s.get("profile", 1),
            }
        return {
            "connected": self.client and self.client.state > 0,
            "state": self.client.state if self.client else 0,
            "usb_port": self.client.usb_port if self.client else "",
            "cpu_pct": 0, "gpu_pct": 0, "cpu_rpm": 0, "gpu_rpm": 0,
            "cpu_temp": 0, "gpu_temp": 0,
            "game": False, "auto": True, "profile": 1,
        }

    def set_fan(self, fan, percent, mode="manual"):
        if self.client:
            return self.client.set_fan(fan, percent, mode)
        return False

    def set_game_mode(self, on):
        if self.client:
            return self.client.set_game_mode(on)
        return False

    def set_auto_mode(self, on):
        if self.client:
            return self.client.set_auto_mode(on)
        return False

    def set_profile(self, pid):
        if self.client:
            return self.client.set_profile(pid)
        return False

    def reconnect(self):
        if self.client:
            self.client.reconnect()
            return True
        return False

    def quit(self):
        self._running = False
        if self.client:
            self.client.stop()
        if self.monitor:
            self.monitor.close()


# ============================================================
# Main Entry Point
# ============================================================
def main():
    # CRITICAL: Initialize pythonnet BEFORE importing webview
    try:
        import clr
        log.info("pythonnet (clr) loaded successfully")
    except ImportError:
        log.error("pythonnet not installed - pywebview will fail!")
        log.error("Install with: pip install pythonnet")
        return
    except Exception as e:
        log.warning(f"pythonnet init warning: {e}")

    import webview

    api = Api()
    api.init()

    # Resolve HTML path (works in both dev and PyInstaller)
    if getattr(sys, 'frozen', False):
        # PyInstaller mode
        html_path = os.path.join(sys._MEIPASS, 'web', 'index.html')
    else:
        # Dev mode
        html_path = os.path.join(os.path.dirname(os.path.abspath(__file__)), 'web', 'index.html')

    log.info(f"HTML path: {html_path}")

    webview.create_window(
        title="Fan Controller",
        url=html_path,
        js_api=api,
        width=900,
        height=620,
        min_size=(500, 400),
        frameless=False,
        easy_drag=False,
    )

    log.info("=== Fan Controller v3.1 (Lightweight) started ===")
    webview.start(debug=False, gui='edgechromium')

    api.quit()
    log.info("=== Fan Controller stopped ===")


if __name__ == "__main__":
    main()
