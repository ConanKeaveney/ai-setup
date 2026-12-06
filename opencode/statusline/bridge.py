import json
import os
import re
import runpy
import sys

from limits import segments


def render(data):
    path = os.path.expanduser("~/.claude/statusline.py")
    renderer = runpy.run_path(path, run_name="opencode_statusline")
    line = renderer["render"](data)
    dim, reset = renderer["DIM"], renderer["R"]
    if not data.get("context_window"):
        line += f" {dim}| ctx unknown{reset}"
    home = os.environ.get("OPENCODE_STATUSLINE_USAGE_HOME")
    usage = " | ".join(segments(renderer, home=home))
    usage = usage.replace("Claude Code", "Claude").replace(
        "limits unknown", "usage unavailable"
    )
    usage = usage.replace("limits stale", "usage stale").replace(" ?", " unavailable")
    usage = usage.replace(", week ", ", week elapsed ").replace("% through", "%")
    usage = re.sub(r"\(resets in ([^)]+)\)", r"reset \1", usage)
    return {"line": line, "limits": usage}


if __name__ == "__main__":
    try:
        print(json.dumps(render(json.load(sys.stdin))))
    except (OSError, ValueError, TypeError, KeyError, RuntimeError, ImportError):
        print(json.dumps({"line": "status unavailable", "limits": "usage unavailable"}))
