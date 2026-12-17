#!/usr/bin/env python3
"""iPad LightBurn remote for the open two-sided job.

One button walks a person through side 1, the flip, and side 2.
The name and phone stay LightBurn variable text (%0 and %1) from the staff list.
Frame is LightBurn's Option-R shortcut. Fire clicks the Start button.
This process never sends Fire unless the iPad posts that step.
"""

import hashlib
import hmac
import json
import re
import subprocess
import threading
import time
import urllib.error
import urllib.request
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from xml.sax.saxutils import escape

ROOT = Path(__file__).resolve().parent
CSV = Path("/Users/braddford/Downloads/Staff names copy.csv")
JOB = Path("/Users/braddford/Library/Mobile Documents/com~apple~CloudDocs/FSI jumk/small stuff.lbrn2")
STATE_PATH = ROOT / "state.json"
SECRET_PATH = ROOT / "secret.txt"
HTML = (ROOT / "index.html").read_text()
PORT = 8787
API = "http://127.0.0.1:19520"
# US keyboard: s = 1, r = 15. Option+S starts, Option+R frames.
KEYS = {"frame": 15, "fire": 1}

LOCK = threading.Lock()
LAST_ERROR = ""

STEPS = ("ready", "frame1", "fire1", "flip", "frame2", "fire2")


def load_people():
    people = []
    for line in CSV.read_text().splitlines():
        if not line.strip():
            continue
        cols = line.split(",")
        full = cols[0].strip()
        phone = cols[1].strip() if len(cols) > 1 else ""
        if not full:
            continue
        parts = full.split()
        first = parts[0]
        last = " ".join(parts[1:]) if len(parts) > 1 else parts[0]
        people.append({"first": first, "last": last, "phone": format_phone(phone), "full": full})
    return people


def format_phone(raw):
    digits = re.sub(r"\D", "", raw or "")
    if len(digits) == 11 and digits.startswith("1"):
        digits = digits[1:]
    if len(digits) == 10:
        return f"{digits[0:3]}-{digits[3:6]}-{digits[6:]}"
    return (raw or "").strip()


PEOPLE = load_people()


def file_current():
    match = re.search(r'<Current Value="(\d+)"', JOB.read_text())
    if not match:
        return 0
    return int(match.group(1))


def load_state():
    if STATE_PATH.exists():
        data = json.loads(STATE_PATH.read_text())
    else:
        data = {"index": file_current(), "step": "ready"}
    data["index"] = max(0, min(int(data.get("index", 0)), len(PEOPLE)))
    if data.get("step") not in STEPS and data.get("step") != "done":
        data["step"] = "ready"
    if data["index"] >= len(PEOPLE):
        data["step"] = "done"
    return data


def save_state(data):
    STATE_PATH.write_text(json.dumps(data))


def lan_url():
    try:
        out = subprocess.check_output(["ipconfig", "getifaddr", "en0"], text=True).strip()
    except subprocess.CalledProcessError:
        out = ""
    host = out or "this-mac"
    return f"http://{host}:{PORT}"


def token(secret):
    minute = str(int(time.time()) // 60).encode()
    return hmac.new(secret.encode(), minute, hashlib.sha256).hexdigest()


def read_secret():
    if SECRET_PATH.exists():
        return SECRET_PATH.read_text().strip()
    return ""


def pair():
    body = json.dumps({
        "application_name": "iPad LightBurn remote",
        "capabilities": ["upload", "state", "project"],
    }).encode()
    req = urllib.request.Request(
        API + "/api/connect",
        data=body,
        headers={"Content-Type": "application/json"},
    )
    try:
        with urllib.request.urlopen(req, timeout=35) as res:
            payload = json.loads(res.read().decode())
    except urllib.error.HTTPError as exc:
        detail = exc.read().decode(errors="replace")
        raise RuntimeError(
            "LightBurn is asking on the Mac. Tap Allow. That box stays up for 30 seconds, then press Next again. "
            + detail[:180]
        ) from exc
    except urllib.error.URLError as exc:
        raise RuntimeError("LightBurn is not open on the Mac.") from exc
    secret = payload.get("secret") or ""
    if not secret:
        raise RuntimeError("LightBurn did not return a pairing secret.")
    SECRET_PATH.write_text(secret)
    SECRET_PATH.chmod(0o600)
    return secret


def ensure_secret():
    secret = read_secret()
    if secret:
        return secret
    return pair()


def close_live_framing():
    """Close LightBurn's live framing window so the next side can load."""
    script = r'''
tell application "LightBurn" to activate
delay 0.2
tell application "System Events"
  tell process "LightBurn"
    key code 53
    delay 0.3
    repeat with w in windows
      set n to name of w as text
      if n contains "Fram" or n contains "Preview" or n contains "Live" then
        if n does not contain "LightBurn" then
          try
            click button "Stop" of w
          end try
          try
            click button "Close" of w
          end try
          try
            click button "Done" of w
          end try
          try
            click button "Cancel" of w
          end try
          try
            click (first button of w whose subrole is "AXCloseButton")
          end try
        end if
      end if
    end repeat
  end tell
end tell
'''
    try:
        osa(script, timeout=8)
    except RuntimeError:
        pass


def wait_for_import(secret):
    """Return once LightBurn finishes opening the file, or after a short fallback."""
    done = threading.Event()

    def listen():
        req = urllib.request.Request(
            API + "/api/events",
            headers={
                "Authorization": "Bearer " + token(secret),
                "Accept": "text/event-stream",
            },
        )
        try:
            with urllib.request.urlopen(req, timeout=4) as res:
                buf = ""
                while not done.is_set():
                    chunk = res.read(512)
                    if not chunk:
                        break
                    buf += chunk.decode(errors="replace")
                    if "file_imported" in buf:
                        done.set()
                        break
        except Exception:
            return

    threading.Thread(target=listen, daemon=True).start()
    time.sleep(0.05)
    return done


def api_open(xml_bytes):
    close_live_framing()
    secret = ensure_secret()
    imported = wait_for_import(secret)
    for attempt in range(2):
        req = urllib.request.Request(
            API + "/api/file/open",
            data=xml_bytes,
            method="POST",
            headers={
                "Authorization": "Bearer " + token(secret),
                "Content-Type": "application/octet-stream",
                "X-Filename": "small stuff.lbrn2",
            },
        )
        try:
            with urllib.request.urlopen(req, timeout=20) as res:
                res.read()
            break
        except urllib.error.HTTPError as exc:
            if exc.code == 401 and attempt == 0:
                if SECRET_PATH.exists():
                    SECRET_PATH.unlink()
                secret = pair()
                continue
            raise RuntimeError(f"LightBurn refused the job ({exc.code}).") from exc
        except urllib.error.URLError as exc:
            raise RuntimeError("LightBurn is not open on the Mac.") from exc
    dismiss_save_prompt()
    imported.wait(1.2)


def osa(script, timeout=8):
    result = subprocess.run(
        ["osascript"],
        input=script,
        text=True,
        capture_output=True,
        timeout=timeout,
    )
    if result.returncode != 0:
        err = (result.stderr or result.stdout or "osascript failed").strip()
        raise RuntimeError(err)
    return (result.stdout or "").strip()


def dismiss_save_prompt():
    script = r'''
tell application "LightBurn" to activate
delay 0.4
tell application "System Events"
  tell process "LightBurn"
    repeat with w in windows
      try
        if exists sheet 1 of w then
          if exists button "Don't Save" of sheet 1 of w then
            click button "Don't Save" of sheet 1 of w
          end if
        end if
      end try
    end repeat
  end tell
end tell
'''
    try:
        osa(script, timeout=6)
    except RuntimeError:
        pass


def send_lightburn_key(kind):
    if kind == "fire":
        script = r'''
tell application "LightBurn" to activate
delay 0.5
tell application "System Events"
  tell process "LightBurn"
    click button "Start" of window 1
  end tell
end tell
'''
    else:
        code = KEYS[kind]
        script = f'''
tell application "LightBurn" to activate
delay 0.3
tell application "System Events"
  key code {code} using option down
end tell
'''
    try:
        osa(script, timeout=8)
    except RuntimeError as exc:
        message = str(exc)
        if "1002" in message or "not allowed" in message.lower() or "assistive" in message.lower():
            raise RuntimeError(
                "The Mac must allow keystrokes once. System Settings, Privacy & Security, Accessibility, turn on the app that is running this remote."
            ) from exc
        raise


def xml_escape(value):
    return escape(value, {'"': "&quot;"})


def strip_backup(xml, old):
    pattern = (
        rf'(<Shape Type="Text"[^>]*Str="{re.escape(old)}"[^>]*?)'
        rf'HasBackupPath="1"([^>]*>)\s*<BackupPath\b.*?</BackupPath>\s*'
    )
    updated, count = re.subn(pattern, r'\1HasBackupPath="0"\2', xml, count=1, flags=re.S)
    if count != 1:
        raise RuntimeError(f"Could not prepare the {old} text.")
    return updated


def replace_str(xml, old, new):
    needle = f'Str="{old}"'
    if needle not in xml:
        raise RuntimeError(f"Missing text {old}.")
    return xml.replace(needle, f'Str="{xml_escape(new)}"', 1)


def fit_last_name(xml, last):
    """Shrink a long vertical name so it stays on the 76 mm card."""
    match = re.search(r'(Str="' + re.escape(xml_escape(last)) + r'"[^>]*\bH=")([^"]+)(")', xml)
    if not match:
        match = re.search(
            r'(\bH=")([^"]+)("[^>]*Str="' + re.escape(xml_escape(last)) + r'")',
            xml,
        )
        if not match:
            return xml
        h = float(match.group(2))
        estimate = max(len(last), 1) * 0.52 * h
        if estimate <= 64:
            return xml
        fitted = f"{h * 64 / estimate:.5f}".rstrip("0").rstrip(".")
        return xml[: match.start(2)] + fitted + xml[match.end(2) :]
    h = float(match.group(2))
    estimate = max(len(last), 1) * 0.52 * h
    if estimate <= 64:
        return xml
    fitted = f"{h * 64 / estimate:.5f}".rstrip("0").rstrip(".")
    return xml[: match.start(2)] + fitted + xml[match.end(2) :]


def set_flag(part, tag, value):
    pattern = rf'(<{tag} Value=")[01](")'
    if re.search(pattern, part):
        return re.sub(pattern, rf"\g<1>{value}\2", part, count=1)
    return part.replace("<tabCount ", f'<{tag} Value="{value}"/>\n        <tabCount ', 1)


def set_side(xml, side):
    parts = xml.split("<CutSetting ")
    rebuilt = [parts[0]]
    for part in parts[1:]:
        head = part[:800]
        if 'Value="Side 1"' in head:
            active = side == 1
        elif 'Value="Side 2"' in head:
            active = side == 2
        else:
            active = None
        if active is not None:
            part = set_flag(part, "doOutput", "1" if active else "0")
            part = set_flag(part, "hide", "0" if active else "1")
        rebuilt.append("<CutSetting " + part)
    return "".join(rebuilt)


def set_current(xml, index):
    updated, count = re.subn(
        r'(<Current Value=")[^"]*(")',
        rf"\g<1>{index}\2",
        xml,
        count=1,
    )
    if count != 1:
        raise RuntimeError("small stuff has no variable-text row.")
    return updated


def set_outline(xml, on):
    parts = xml.split("<CutSetting ")
    rebuilt = [parts[0]]
    for part in parts[1:]:
        if 'Value="Register"' in part[:800]:
            part = set_flag(part, "doOutput", "1" if on else "0")
            part = set_flag(part, "hide", "0")
        rebuilt.append("<CutSetting " + part)
    return "".join(rebuilt)


def build_job(index, side):
    xml = JOB.read_text()
    xml = set_current(xml, index)
    xml = set_side(xml, side)
    xml = set_outline(xml, False)
    return xml


def view(data, error=""):
    done = data.get("step") == "done"
    index = data.get("index", 0)
    if done or index >= len(PEOPLE):
        person = {"first": "", "last": "", "phone": "", "full": ""}
    else:
        person = PEOPLE[index]
    step = data.get("step", "ready")
    side = 2 if step in ("flip", "frame2", "fire2") else 1
    if done:
        headline, subhead, kicker = "Done", "", ""
        button, tone, hint = "Done", "go", "That was the last person."
        side = 0
    elif step == "flip":
        headline, subhead = "Flip", person["full"]
        kicker, button, tone = "Turn the card over", "Next", "go"
        hint = "Next loads the name side and frames it."
    elif step in ("frame1", "frame2"):
        headline, subhead = person["first"], person["last"]
        kicker, button, tone = f"Side {side}", "Frame", "go"
        hint = "Red frame around this side. Layer 00 does not cut."
    elif step in ("fire1", "fire2"):
        headline, subhead = person["first"], person["last"]
        kicker, button, tone = f"Side {side}", "Fire", "fire"
        hint = "This starts the laser."
    else:
        headline, subhead = person["first"], person["last"]
        kicker, button, tone = "Side 1", "Next", "go"
        hint = "Next loads this side and frames it."
        if not read_secret():
            hint = "First press only: tap Allow on the Mac."
    return {
        "index": index,
        "total": len(PEOPLE),
        "step": step,
        "headline": headline,
        "subhead": subhead,
        "phone": "" if step == "flip" or done else person["phone"],
        "side": side,
        "kicker": kicker,
        "button": button,
        "tone": tone,
        "hint": hint,
        "done": done,
        "can_back": step in ("frame1", "frame2", "fire1", "fire2"),
        "can_skip": step == "ready" and not done,
        "paired": bool(read_secret()),
        "error": error or LAST_ERROR,
        "lan": lan_url(),
        "busy": False,
    }


def go_next(data):
    step = data["step"]
    person = PEOPLE[data["index"]]
    if step == "ready":
        xml = build_job(data["index"], 1)
        JOB.write_text(xml)
        api_open(xml.encode())
        send_lightburn_key("frame")
        data["step"] = "fire1"
    elif step == "frame1":
        send_lightburn_key("frame")
        data["step"] = "fire1"
    elif step == "fire1":
        send_lightburn_key("fire")
        data["step"] = "flip"
    elif step == "flip":
        xml = build_job(data["index"], 2)
        JOB.write_text(xml)
        api_open(xml.encode())
        send_lightburn_key("frame")
        data["step"] = "fire2"
    elif step == "frame2":
        send_lightburn_key("frame")
        data["step"] = "fire2"
    elif step == "fire2":
        send_lightburn_key("fire")
        if data.pop("once", False):
            data["index"] = len(PEOPLE)
            data["step"] = "done"
        else:
            data["index"] += 1
            data["step"] = "done" if data["index"] >= len(PEOPLE) else "ready"
    save_state(data)


def go_back(data):
    step = data["step"]
    if step == "frame1":
        data["step"] = "ready"
    elif step == "fire1":
        data["step"] = "frame1"
    elif step == "frame2":
        data["step"] = "flip"
    elif step == "fire2":
        data["step"] = "frame2"
    save_state(data)


def go_skip(data):
    if data["step"] != "ready":
        return
    data["index"] += 1
    data["step"] = "done" if data["index"] >= len(PEOPLE) else "ready"
    save_state(data)


class Handler(BaseHTTPRequestHandler):
    def log_message(self, fmt, *args):
        return

    def send_json(self, payload, code=200):
        raw = json.dumps(payload).encode()
        self.send_response(code)
        self.send_header("Content-Type", "application/json")
        self.send_header("Cache-Control", "no-store")
        self.send_header("Content-Length", str(len(raw)))
        self.end_headers()
        self.wfile.write(raw)

    def do_GET(self):
        if self.path.startswith("/api/state"):
            with LOCK:
                self.send_json(view(load_state()))
            return
        if self.path.split("?", 1)[0] not in ("/", "/index.html"):
            self.send_error(404)
            return
        raw = HTML.encode()
        self.send_response(200)
        self.send_header("Content-Type", "text/html; charset=utf-8")
        self.send_header("Cache-Control", "no-store")
        self.send_header("Content-Length", str(len(raw)))
        self.end_headers()
        self.wfile.write(raw)

    def do_POST(self):
        global LAST_ERROR
        path = self.path.split("?", 1)[0]
        if path not in ("/api/press", "/api/back", "/api/skip"):
            self.send_error(404)
            return
        with LOCK:
            data = load_state()
            LAST_ERROR = ""
            try:
                if data.get("step") == "done":
                    pass
                elif path == "/api/press":
                    go_next(data)
                elif path == "/api/back":
                    go_back(data)
                else:
                    go_skip(data)
            except Exception as exc:
                LAST_ERROR = str(exc)
            self.send_json(view(load_state(), LAST_ERROR))


def main():
    server = ThreadingHTTPServer(("0.0.0.0", PORT), Handler)
    print(f"iPad LightBurn remote on {lan_url()}", flush=True)
    server.serve_forever()


if __name__ == "__main__":
    main()
