"""Demo controls: start, stop and hard-kill the project's own sensor scripts from the web page.

The dashboard only ever runs a fixed list of the project's scripts with fixed arguments
(the same ones the PowerShell demos use); the page can switch LWT / retain / QoS options,
nothing else. The routes that call this refuse any request that is not from this computer.

Stopping:
- stop()  -> the script gets a KeyboardInterrupt, exactly like Ctrl+C in its own window:
             it sends DISCONNECT, so the broker discards the Last Will.
- kill()  -> the process (and on Windows the real interpreter behind the venv launcher)
             is force-killed: no DISCONNECT, so the broker publishes the Last Will.

Scripts started here log to a temporary folder (MQTT_LOG_DIR), never to evidence/, so a
classroom demo cannot overwrite the logs the reports quote.
"""

from __future__ import annotations

import os
import subprocess
import sys
import tempfile
import threading
import time
from dataclasses import dataclass, field
from pathlib import Path

# Runs a script with a stdin watcher: the line "stop" (or the pipe closing because the
# dashboard went away) raises SIGINT, i.e. exactly Ctrl+C: KeyboardInterrupt in the script,
# and it also wakes the script from time.sleep() at once. On Linux/macOS the signal is sent
# to the main thread itself: raised in the watcher thread it would not wake the main
# thread's sleep.
_WRAPPER = (
    "import os, runpy, signal, sys, threading\n"
    "script = sys.argv[1]\n"
    "sys.argv = sys.argv[1:]\n"
    "sys.path.insert(0, os.path.dirname(os.path.abspath(script)))\n"
    "def _watch():\n"
    "    for line in sys.stdin:\n"
    "        if line.strip() == 'stop':\n"
    "            break\n"
    "    if hasattr(signal, 'pthread_kill'):\n"
    "        signal.pthread_kill(threading.main_thread().ident, signal.SIGINT)\n"
    "    else:\n"
    "        signal.raise_signal(signal.SIGINT)\n"
    "threading.Thread(target=_watch, daemon=True).start()\n"
    "runpy.run_path(script, run_name='__main__')\n"
)


@dataclass(frozen=True)
class Spec:
    id: str
    project: str            # "4.1" or "4.3"
    label: str
    topic: str
    script: str             # relative to the project root
    base_args: tuple
    options: dict           # option name -> default value
    note: str = ""


# Sensors started from the page report every 10 s by default (slow enough to talk over in
# class); the PowerShell demos keep the brief's timings (4.1 step 3: every 5 s).
WEB_INTERVAL_S = 10
INTERVAL_CHOICES = (5, 10, 15, 30)


def _plant(id_, topic, lo, hi, lwt=False, retain=False, note=""):
    return Spec(id_, "4.3", topic.split("/", 1)[1], topic, "mp4_3_dashboard/sensor.py",
                (topic, "--min", str(lo), "--max", str(hi)),
                {"interval": WEB_INTERVAL_S, "lwt": lwt, "retain": retain}, note)


# Same sensors, ranges and LWT/retain defaults as scripts/run_mp4_3_demo.ps1 and the 4.1 run_demo.ps1 publisher.
SPECS: dict[str, Spec] = {s.id: s for s in (
    Spec("line3", "4.1", "Line 3 temperature", "factory/line3/temperature",
         "part_a_mqtt/sensor_publisher.py", (),
         {"interval": WEB_INTERVAL_S, "qos": 1, "retain_first_only": False},
         "LWT is always registered on factory/line3/status"),
    _plant("a_temp", "plant1/lineA/temperature", 70, 95, lwt=True, retain=True),
    _plant("a_vib", "plant1/lineA/vibration", 2, 8),
    _plant("b_temp", "plant1/lineB/temperature", 60, 92),
    _plant("b_hum", "plant1/lineB/humidity", 40, 90, note="the 'new' sensor of the demo"),
)}


@dataclass
class Running:
    proc: subprocess.Popen
    options: dict
    started: float
    stopping: str = ""          # "", "clean" or "kill"
    log: list = field(default_factory=list)


class DemoControl:
    def __init__(self, root: Path, python: str | None = None, log_dir: Path | None = None,
                 broker: tuple[str, int] = ("localhost", 1883)):
        self.root = Path(root)
        self.python = python or sys.executable
        self.log_dir = Path(log_dir or Path(tempfile.gettempdir()) / "unit4_dashboard_demo_logs")
        self.broker = broker
        self._running: dict[str, Running] = {}
        self._last_exit: dict[str, dict] = {}
        self._lock = threading.Lock()

    # ---- options ------------------------------------------------------------------
    @staticmethod
    def clean_options(spec: Spec, raw: dict | None) -> dict:
        raw = raw or {}
        out = {}
        for name, default in spec.options.items():
            value = raw.get(name, default)
            if name == "interval":
                try:
                    value = int(float(value))
                except (TypeError, ValueError):
                    raise ValueError("interval must be a number of seconds")
                if value not in INTERVAL_CHOICES:
                    raise ValueError(f"interval must be one of {INTERVAL_CHOICES} s")
            elif name == "qos":
                try:
                    value = int(value)
                except (TypeError, ValueError):
                    raise ValueError("qos must be 0, 1 or 2")
                if value not in (0, 1, 2):
                    raise ValueError("qos must be 0, 1 or 2")
            else:
                value = value in (True, 1, "1", "true", "on", "yes")
            out[name] = value
        return out

    def command(self, spec: Spec, options: dict) -> list[str]:
        args = list(spec.base_args)
        if "interval" in options:
            args += ["--interval", str(options["interval"])]
        if options.get("lwt"):
            args.append("--lwt")
        if options.get("retain"):
            args.append("--retain")
        if "qos" in options:
            args += ["--qos", str(options["qos"])]
        if options.get("retain_first_only"):
            args.append("--retain-first-only")
        return [self.python, "-u", "-c", _WRAPPER, str(self.root / spec.script), *args]

    # ---- process control ------------------------------------------------------------
    def _reap_locked(self) -> None:
        for sid, r in list(self._running.items()):
            code = r.proc.poll()
            if code is not None:
                how = {"clean": "stopped cleanly (DISCONNECT sent)",
                       "kill": "killed (no DISCONNECT)"}.get(r.stopping, f"exited (code {code})")
                self._last_exit[sid] = {"how": how, "at": time.time()}
                del self._running[sid]

    def start(self, sid: str, raw_options: dict | None = None) -> dict:
        spec = SPECS.get(sid)
        if spec is None:
            raise KeyError(sid)
        options = self.clean_options(spec, raw_options)
        with self._lock:
            self._reap_locked()
            if sid in self._running:
                raise RuntimeError(f"{spec.label} is already running")
            self.log_dir.mkdir(parents=True, exist_ok=True)
            env = dict(os.environ, MQTT_LOG_DIR=str(self.log_dir), PYTHONUNBUFFERED="1")
            kwargs = {}
            if os.name == "nt":
                kwargs["creationflags"] = subprocess.CREATE_NO_WINDOW
            else:
                kwargs["start_new_session"] = True
            proc = subprocess.Popen(self.command(spec, options), cwd=self.root, env=env,
                                    stdin=subprocess.PIPE, stdout=subprocess.DEVNULL,
                                    stderr=subprocess.DEVNULL, text=True, **kwargs)
            self._running[sid] = Running(proc, options, time.time())
            self._last_exit.pop(sid, None)
        return self.status_of(sid)

    def stop(self, sid: str) -> dict:
        """Clean stop: KeyboardInterrupt in the script, which then sends DISCONNECT."""
        with self._lock:
            self._reap_locked()
            r = self._running.get(sid)
            if r is None:
                raise RuntimeError("not running")
            if r.stopping:
                return self.status_of(sid)      # already asked to stop
            r.stopping = "clean"
            try:
                r.proc.stdin.write("stop\n")
                r.proc.stdin.flush()
                r.proc.stdin.close()
            except (OSError, ValueError):
                pass
        return self.status_of(sid)

    def kill(self, sid: str) -> dict:
        """Hard kill: no DISCONNECT, so the broker publishes the Last Will (if one is set)."""
        with self._lock:
            self._reap_locked()
            r = self._running.get(sid)
            if r is None:
                raise RuntimeError("not running")
            r.stopping = "kill"
            pid = r.proc.pid
            if os.name == "nt":
                # /T also kills the real interpreter the venv launcher started.
                subprocess.run(["taskkill", "/F", "/T", "/PID", str(pid)],
                               stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
                               creationflags=subprocess.CREATE_NO_WINDOW)
            else:
                import signal
                try:
                    os.killpg(pid, signal.SIGKILL)
                except OSError:
                    r.proc.kill()
        return self.status_of(sid)

    def shutdown(self) -> None:
        """Stop every sensor this dashboard started (clean stop), e.g. on exit."""
        with self._lock:
            ids = list(self._running)
        for sid in ids:
            try:
                self.stop(sid)
            except RuntimeError:
                pass

    # ---- retained -------------------------------------------------------------------
    @staticmethod
    def status_topic(spec: Spec) -> str:
        if spec.project == "4.1":
            return spec.topic.rsplit("/", 1)[0] + "/status"
        return spec.topic + "/status"

    def running_status_topics(self) -> set[str]:
        with self._lock:
            self._reap_locked()
            # Only sensors that actually publish a status (4.1 always; 4.3 with LWT on).
            return {self.status_topic(SPECS[sid]) for sid, r in self._running.items()
                    if SPECS[sid].project == "4.1" or r.options.get("lwt")}

    def retained_topics(self, project: str) -> list[str]:
        topics = []
        for s in SPECS.values():
            if s.project == project:
                topics += [s.topic, self.status_topic(s)]
        return sorted(set(topics))

    def clear_retained(self, project: str, still_online=lambda topic: False) -> dict:
        """Publish an empty retained message to each demo topic: the broker deletes it.

        The status of a sensor that is still online is kept: the sensors announce "online"
        only once, when they connect, so deleting it would leave every later subscriber
        without a status until the sensor restarts.
        """
        if project not in ("4.1", "4.3"):
            raise ValueError("project must be 4.1 or 4.3")
        import paho.mqtt.publish as publish
        running = self.running_status_topics()
        statuses = {self.status_topic(s) for s in SPECS.values() if s.project == project}
        kept = [t for t in self.retained_topics(project)
                if t in statuses and (t in running or still_online(t))]
        topics = [t for t in self.retained_topics(project) if t not in kept]
        publish.multiple([{"topic": t, "payload": b"", "qos": 1, "retain": True} for t in topics],
                         hostname=self.broker[0], port=self.broker[1],
                         client_id="", keepalive=10)
        return {"cleared": topics, "kept": kept}

    # ---- state ----------------------------------------------------------------------
    def status_of(self, sid: str) -> dict:
        spec = SPECS[sid]
        r = self._running.get(sid)
        state = "stopped"
        if r is not None:
            state = {"clean": "stopping", "kill": "stopping"}.get(r.stopping, "running")
        return {
            "id": sid, "project": spec.project, "label": spec.label, "topic": spec.topic,
            "note": spec.note, "defaults": spec.options,
            "options": r.options if r else spec.options,
            "state": state, "pid": r.proc.pid if r else None,
            "uptime_s": round(time.time() - r.started) if r else None,
            "last_exit": self._last_exit.get(sid),
        }

    def status(self, project: str | None = None) -> dict:
        with self._lock:
            self._reap_locked()
            sensors = [self.status_of(s.id) for s in SPECS.values()
                       if project is None or s.project == project]
        return {"sensors": sensors, "log_dir": str(self.log_dir)}
