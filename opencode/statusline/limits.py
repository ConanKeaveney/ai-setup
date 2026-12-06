import fcntl
import hashlib
import json
import math
import os
import re
import subprocess
import sys
import tempfile
import time
import urllib.request
from datetime import datetime
from pathlib import Path
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

MAX_AGE = 300
POLL_INTERVAL = 60
USAGE_URL = "https://chatgpt.com/backend-api/wham/usage"


def number(value):
    return type(value) in (int, float) and math.isfinite(value)


def read_json(path):
    try:
        value = json.loads(path.read_text())
        return value if isinstance(value, dict) else {}
    except (OSError, ValueError):
        return {}


def recent(value, now, age=MAX_AGE):
    return number(value) and 0 <= now - value <= age


class NoRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        return None


def fetch_codex(auth):
    tokens = auth.get("tokens") or {}
    token, account = tokens.get("access_token"), tokens.get("account_id")
    if (
        not isinstance(token, str)
        or not token
        or not isinstance(account, str)
        or not account
    ):
        raise ValueError("Codex sign-in unavailable")
    request = urllib.request.Request(
        USAGE_URL,
        headers={
            "Authorization": f"Bearer {token}",
            "ChatGPT-Account-Id": account,
            "User-Agent": "codex-cli",
        },
    )
    with urllib.request.build_opener(NoRedirect).open(request, timeout=1.5) as response:
        raw = response.read(1048577)
    if len(raw) > 1048576:
        raise ValueError("Usage response too large")
    value = json.loads(raw)
    limits = value.get("rate_limit")
    if not isinstance(limits, dict):
        raise TypeError("Usage limits unavailable")
    return {key: limits.get(key) for key in ("primary_window", "secondary_window")}


def codex_snapshot(home, now, fetch=fetch_codex):
    root = Path(os.environ.get("CODEX_HOME", home / ".codex"))
    auth = read_json(root / "auth.json")
    tokens = auth.get("tokens")
    if (
        not isinstance(tokens, dict)
        or not tokens.get("account_id")
        or not tokens.get("access_token")
    ):
        return {}
    identity = hashlib.sha256(str(tokens["account_id"]).encode()).hexdigest()
    directory = home / ".cache/opencode-statusline"
    directory.mkdir(mode=0o700, parents=True, exist_ok=True)
    path = directory / f"codex-{identity}.json"
    snapshot = read_json(path)
    if recent(snapshot.get("checked_at"), now, POLL_INTERVAL):
        return snapshot
    with (directory / f"codex-{identity}.lock").open("a") as lock:
        try:
            fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except BlockingIOError:
            return snapshot
        snapshot = read_json(path)
        if recent(snapshot.get("checked_at"), now, POLL_INTERVAL):
            return snapshot
        try:
            limits = fetch(auth)
            snapshot = {"captured_at": now, "rate_limits": limits}
        except (OSError, ValueError, TypeError) as error:
            snapshot["error"] = type(error).__name__
        snapshot["checked_at"] = now
        fd, temporary = tempfile.mkstemp(dir=directory, prefix=".codex-")
        try:
            with os.fdopen(fd, "w") as output:
                json.dump(snapshot, output)
            os.replace(temporary, path)
        finally:
            if os.path.exists(temporary):
                os.unlink(temporary)
    return snapshot


def duration(seconds, rounding=math.ceil):
    minutes = rounding(seconds / 60)
    hours, minutes = divmod(minutes, 60)
    days, hours = divmod(hours, 24)
    return (
        f"{days}d{hours}h"
        if days
        else f"{hours}h{minutes:02d}m"
        if hours
        else f"{minutes}m"
    )


WEEK = 604800


def window(label, value, now, pct_key, reset_key, renderer, length=None):
    if not isinstance(value, dict):
        return f"{label} ?"
    percent, reset = value.get(pct_key), value.get(reset_key)
    if not number(percent) or not 0 <= percent <= 100:
        return f"{label} ?"
    if reset is None:
        return f"{renderer['pct_color'](percent)}{label} {percent:.0f}%{renderer['R']} used (reset unknown)"
    if not number(reset) or reset <= now:
        return f"{label} ?"
    through = ""
    if length == WEEK:
        elapsed = min(100, max(0, 100 * (1 - (reset - now) / WEEK)))
        through = f", week {elapsed:.0f}% through"
    return (
        f"{renderer['pct_color'](percent)}{label} {percent:.0f}%{renderer['R']}"
        f" used{through} (resets in {duration(reset - now)})"
    )


def claude_week(limits, now, renderer):
    return window(
        "7d",
        limits.get("seven_day"),
        now,
        "used_percentage",
        "resets_at",
        renderer,
        WEEK,
    )


def parse_claude_week(output, now):
    match = re.search(
        r"^Current week \(all models\):\s*(\d+(?:\.\d+)?)% used\b(.*)$",
        output,
        re.MULTILINE,
    )
    if not match or float(match[1]) > 100:
        raise ValueError("No weekly subscription usage")
    week = {"used_percentage": float(match[1])}
    reset = re.search(r"resets (\w+ \d+) at (\d+(?::\d+)?[ap]m) \(([^)]+)\)", match[2])
    if reset:
        try:
            zone = ZoneInfo(reset[3])
            year = datetime.fromtimestamp(now, zone).year
            for candidate in (year, year + 1):
                stamp = (
                    datetime.strptime(
                        f"{candidate} {reset[1]} {reset[2]}",
                        "%Y %b %d %I:%M%p" if ":" in reset[2] else "%Y %b %d %I%p",
                    )
                    .replace(tzinfo=zone)
                    .timestamp()
                )
                if now < stamp <= now + WEEK + 60:
                    week["resets_at"] = stamp
                    break
        except (ValueError, ZoneInfoNotFoundError):
            pass
    return {"captured_at": now, "rate_limits": {"seven_day": week}}


def refresh_claude(path):
    with tempfile.TemporaryDirectory() as cwd:
        result = subprocess.run(
            ["claude", "-p", "--tools", "", "--no-session-persistence", "/usage"],
            cwd=cwd,
            stdin=subprocess.DEVNULL,
            capture_output=True,
            text=True,
            timeout=20,
            check=True,
        )
    snapshot = parse_claude_week(result.stdout, time.time())
    with tempfile.NamedTemporaryFile(mode="w", dir=path.parent, delete=False) as out:
        json.dump(snapshot, out)
    os.replace(out.name, path)


def claude_snapshot(home, now, poll):
    export = read_json(home / ".claude/state/rate-limits.json")
    directory = home / ".cache/opencode-statusline"
    path = directory / "claude-week.json"
    candidates = [
        item
        for item in (export, read_json(path))
        if number(item.get("captured_at"))
        and item["captured_at"] <= now
        and isinstance(item.get("rate_limits"), dict)
        and isinstance(item["rate_limits"].get("seven_day"), dict)
    ]
    latest = max(candidates, key=lambda item: item["captured_at"], default={})
    if not poll or recent(latest.get("captured_at"), now):
        return latest
    try:
        directory.mkdir(mode=0o700, parents=True, exist_ok=True)
        with (directory / "claude-week.lock").open("a+") as lock:
            fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
            lock.seek(0)
            if recent(float(lock.read() or 0), now, POLL_INTERVAL):
                return latest
            lock.seek(0)
            lock.truncate()
            lock.write(str(now))
            lock.flush()
            subprocess.Popen(
                [sys.executable, __file__, "--refresh-claude", str(path)],
                pass_fds=(lock.fileno(),),
                start_new_session=True,
                stdin=subprocess.DEVNULL,
                stdout=subprocess.DEVNULL,
                stderr=subprocess.DEVNULL,
            )
    except (OSError, ValueError):
        pass
    return latest


def segment(name, snapshot, now, renderer, codex=False):
    captured = snapshot.get("captured_at")
    if not recent(captured, now):
        if not number(captured) or captured >= now:
            return f"{name} limits unknown"
        limits = snapshot.get("rate_limits")
        if codex or not isinstance(limits, dict):
            return f"{name} limits stale"
        week = claude_week(limits, now, renderer)
        if week.endswith(" ?"):
            return f"{name} limits stale"
        return f"{name} {week} as of {duration(now - captured, math.floor)} ago"
    limits = snapshot.get("rate_limits")
    if not isinstance(limits, dict):
        return f"{name} limits unknown"
    if codex:
        windows = []
        for key in ("primary_window", "secondary_window"):
            value = limits.get(key)
            seconds = (
                value.get("limit_window_seconds") if isinstance(value, dict) else None
            )
            if not number(seconds) or seconds <= 0:
                continue
            if seconds % 86400 == 0:
                label = f"{seconds / 86400:g}d"
            elif seconds % 3600 == 0:
                label = f"{seconds / 3600:g}h"
            else:
                label = f"{seconds / 60:g}m"
            windows.append(
                window(label, value, now, "used_percent", "reset_at", renderer, seconds)
            )
    else:
        windows = (
            [claude_week(limits, now, renderer)]
            if limits.get("seven_day") is not None
            else []
        )
    return f"{name} {' '.join(windows)}" if windows else f"{name} limits unknown"


def segments(renderer, home=None, now=None, fetch=fetch_codex):
    poll_claude = home is None
    home = Path.home() if home is None else Path(home)
    now = time.time() if now is None else now
    claude = claude_snapshot(home, now, poll_claude)
    try:
        codex = codex_snapshot(home, now, fetch)
    except (OSError, ValueError, TypeError):
        codex = {}
    return [
        segment("Claude Code", claude, now, renderer),
        segment("Codex", codex, now, renderer, codex=True),
    ]


if __name__ == "__main__" and len(sys.argv) == 3 and sys.argv[1] == "--refresh-claude":
    refresh_claude(Path(sys.argv[2]))
