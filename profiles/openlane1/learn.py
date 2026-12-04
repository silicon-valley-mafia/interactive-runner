#!/usr/bin/env python3
"""Learning log (R7) for the OpenLane profiles: one short entry per command, not the full log.

  learn.py <command file> <full output log> <exit code> <seconds>

Appends to $IR_STATE/ol-learn.md (whole session) and copies it to $IR_FILES/learn.md, so every command's
files/<name>/learn.md holds the log so far. Key lines = OpenLane step / error / warning / summary lines.
"""
import os, re, shutil, sys, time

KEY = re.compile(r"\[(ERROR|CRITICAL|WARNING|STEP \d+|SUCCESS)\]|^\[(ERROR|WARNING) [A-Z]+-\d+\]|"
                 r"Flow complete|violations?\b|Slack|\bslack\b|Number of cells|"
                 r"Error|error:|Traceback", re.I)
MAX_KEY, MAX_WARN, MAX_CMD = 20, 5, 4


def command_lines(path):
    try:
        lines = [l.rstrip() for l in open(path, errors="replace")]
    except OSError:
        return ["?"]
    lines = [l for l in lines if l.strip() and not l.lstrip().startswith("#")]
    return lines[:MAX_CMD] + (["..."] if len(lines) > MAX_CMD else [])


def key_lines(path):
    try:
        lines = [l.rstrip() for l in open(path, errors="replace")]
    except OSError:
        return [], 0
    keys, warns, nwarn = [], 0, 0
    for l in lines:
        if not KEY.search(l):
            continue
        if "WARNING" in l.upper() and "ERROR" not in l.upper():
            nwarn += 1
            if warns >= MAX_WARN:
                continue
            warns += 1
        keys.append(l[:240])
    if len(keys) > MAX_KEY:  # keep the first steps and the end (errors usually are at the end)
        keys = keys[:6] + ["..."] + keys[-(MAX_KEY - 7):]
    tail = [l[:240] for l in lines[-3:] if l.strip()]
    return keys + (["-- last lines:"] + tail if tail else []), nwarn


def entry(cmd_file, log, rc, secs):
    name = os.environ.get("IR_CMD_NAME", os.path.basename(cmd_file))
    keys, nwarn = key_lines(log)
    out = [f"## {name}  exit {rc}  {secs} s  ({time.strftime('%H:%M:%SZ', time.gmtime())})", "", "```"]
    out += command_lines(cmd_file)
    out += ["```"]
    if keys:
        out += ["", f"key lines ({nwarn} warning line(s) in total):", "", "```"] + keys + ["```"]
    return "\n".join(out) + "\n\n"


def main():
    cmd_file, log, rc, secs = sys.argv[1:5]
    state = os.environ.get("IR_STATE", "/tmp")
    book = os.path.join(state, "ol-learn.md")
    new = not os.path.exists(book)
    with open(book, "a") as f:
        if new:
            f.write(f"# Learning log: session {os.environ.get('IR_SESSION', '?')} "
                    f"({os.environ.get('IR_OL_TOOL', '?')}, run tag {os.environ.get('IR_OL_TAG', '?')})\n\n")
        f.write(entry(cmd_file, log, rc, secs))
    files = os.environ.get("IR_FILES")
    if files:
        os.makedirs(files, exist_ok=True)
        shutil.copyfile(book, os.path.join(files, "learn.md"))


if __name__ == "__main__":
    main()
