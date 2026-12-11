#!/usr/bin/env python3
"""vcdwave - render a VCD waveform to a PNG (EPWave-style), used by `sim wave` (docs/SIM.md).

  vcdwave.py FILE.vcd [-s sig1,sig2,...] [-t T0:T1] [-o OUT.png]

-s  signals: leaf name (q), a path suffix (dut.q) or the full path (counter_tb.dut.q). Default: every signal of
    the top scope (at most 24). A name that matches nothing is an error (exit 2) listing what exists.
-t  time window, start:end, either end may be empty. Plain numbers are VCD time units; a unit suffix
    (s ms us ns ps fs) converts, e.g. 20ns:120ns.
-o  output PNG (default <vcd stem>_wave.png next to the VCD).
Prints a short summary on stderr and the PNG path as the only stdout line.
"""
import argparse
import os
import re
import sys

UNITS = {"s": 1.0, "ms": 1e-3, "us": 1e-6, "ns": 1e-9, "ps": 1e-12, "fs": 1e-15}
MAX_DEFAULT = 24
REAL_RE = re.compile(r"[-+0-9.eE]+")


def die(msg):
    print("sim wave: " + msg, file=sys.stderr)
    sys.exit(2)


class Var:
    def __init__(self, code, path, width):
        self.code, self.path, self.width = code, path, width


def parse(path):
    """Return (timescale_seconds, timescale_text, vars list, changes {code: [(t, value)]}, last_time)."""
    with open(path, "r", errors="replace") as fh:
        toks = fh.read().split()
    i, n = 0, len(toks)
    scope, vars_, ts_text, ts_sec = [], [], "1s", 1.0
    while i < n:
        t = toks[i]
        if t == "$enddefinitions":
            while i < n and toks[i] != "$end":
                i += 1
            i += 1
            break
        if t in ("$timescale", "$scope", "$var", "$upscope", "$date", "$version", "$comment"):
            j = i + 1
            body = []
            while j < n and toks[j] != "$end":
                body.append(toks[j])
                j += 1
            if t == "$timescale" and body:
                ts_text = "".join(body)
                m = re.fullmatch(r"(\d+)([munpf]?s)", ts_text)
                if m:
                    ts_sec = int(m.group(1)) * UNITS[m.group(2)]
            elif t == "$scope" and len(body) >= 2:
                scope.append(body[1])
            elif t == "$upscope" and scope:
                scope.pop()
            elif t == "$var" and len(body) >= 4:
                try:
                    width = int(body[1])
                except ValueError:
                    width = 1
                vars_.append(Var(body[2], ".".join(scope + [body[3]]), width))
            i = j + 1
            continue
        i += 1
    if not vars_:
        die("%s has no $var definitions (is it a VCD file?)" % path)
    changes = {v.code: [] for v in vars_}
    now, last = 0, 0
    while i < n:
        t = toks[i]
        c0 = t[0]
        if c0 == "#":
            try:
                now = int(t[1:])
            except ValueError:
                now = int(float(t[1:]))
            last = max(last, now)
            i += 1
        elif c0 == "$":
            i += 1
        elif c0 in "bBrR":
            if i + 1 < n and toks[i + 1] in changes:
                changes[toks[i + 1]].append((now, t[1:].lower()))
            i += 2
        elif c0 in "01xXzZ":
            if t[1:] in changes:
                changes[t[1:]].append((now, c0.lower()))
            i += 1
        else:
            i += 1
    return ts_sec, ts_text, vars_, changes, last


def parse_time(text, ts_sec, default):
    text = text.strip()
    if not text:
        return default
    m = re.fullmatch(r"([0-9]*\.?[0-9]+)\s*([munpf]?s)?", text)
    if not m:
        die("bad time %r (use a number of VCD units or e.g. 20ns)" % text)
    val = float(m.group(1))
    if m.group(2):
        val = val * UNITS[m.group(2)] / ts_sec
    return int(round(val))


def pick(vars_, wanted):
    by_path = {}
    for v in vars_:
        by_path.setdefault(v.path, v)
    allv = list(by_path.values())
    if not wanted:
        depth = min(v.path.count(".") for v in allv)
        top = [v for v in allv if v.path.count(".") == depth]
        return top[:MAX_DEFAULT], len(top) > MAX_DEFAULT
    out = []
    for w in wanted:
        hits = [v for v in allv if v.path == w or v.path.endswith("." + w)]
        if not hits:
            names = ", ".join(sorted(v.path for v in allv)[:60])
            die("no signal %r in the VCD; signals: %s" % (w, names))
        hits.sort(key=lambda v: (v.path.count("."), v.path))
        out.append(hits[0])
    return out, False


def value_at(ch, t):
    """Value in effect at time t (last change at or before t), or None."""
    val = None
    for tt, vv in ch:
        if tt > t:
            break
        val = vv
    return val


def is_real(v):
    return bool(REAL_RE.fullmatch(v)) and not re.fullmatch(r"[01]+", v)


def label(val, width):
    if val is None:
        return ""
    if re.fullmatch(r"[01]+", val):
        num = int(val, 2)
        return format(num, "X") if width > 1 else str(num)
    if set(val) <= {"x"}:
        return "x"
    if set(val) <= {"z"}:
        return "z"
    return val[:10]


def segments(ch, t0, t1):
    """[(start, end, value)] covering [t0, t1], merged when the value does not change."""
    segs, cur, start = [], value_at(ch, t0), t0
    for tt, vv in ch:
        if tt <= t0:
            continue
        if tt >= t1:
            break
        if vv != cur:
            segs.append((start, tt, cur))
            start, cur = tt, vv
    segs.append((start, t1, cur))
    return segs


def display_unit(t0, t1, ts_sec):
    """(name, factor): tick labels read like EPWave (e.g. ns); factor converts VCD units -> display units."""
    span_s = max(t1 - t0, 1) * ts_sec
    for name in ("s", "ms", "us", "ns", "ps"):
        if span_s / UNITS[name] >= 1:
            return name, ts_sec / UNITS[name]
    return "fs", ts_sec / UNITS["fs"]


def fmt(v):
    return ("%.3f" % v).rstrip("0").rstrip(".")


def render(vcd, sigs, t0, t1, ts_sec, changes, out):
    import matplotlib
    matplotlib.use("Agg")
    import matplotlib.pyplot as plt

    rows = len(sigs)
    fig, ax = plt.subplots(figsize=(13, 0.55 * rows + 1.1), dpi=100)
    span = max(t1 - t0, 1)
    names = [s.path.split(".")[-1] for s in sigs]
    dup = {nm for nm in names if names.count(nm) > 1}
    ticks, tick_labels = [], []
    green, blue, red, amber = "#1f9d55", "#1f6feb", "#e3342f", "#d4a017"
    for r, s in enumerate(sigs):
        y = rows - 1 - r
        lo, hi = y + 0.15, y + 0.8
        mid = (lo + hi) / 2
        segs = segments(changes.get(s.code, []), t0, t1)
        for a, b, v in segs:
            if v is None:
                continue
            if s.width == 1 and v in ("0", "1"):
                yy = hi if v == "1" else lo
                ax.plot([a, b], [yy, yy], color=green, lw=1.4)
            elif v and set(v) <= {"z"}:
                ax.plot([a, b], [mid, mid], color=amber, lw=1.4)
            elif "x" in v and not is_real(v):
                ax.fill_between([a, b], lo, hi, color=red, alpha=0.35, lw=0)
                ax.plot([a, b], [lo, lo], color=red, lw=1)
                ax.plot([a, b], [hi, hi], color=red, lw=1)
            else:
                d = min(span * 0.004, (b - a) / 3)
                ax.plot([a, a + d, b - d, b, b - d, a + d, a], [mid, hi, hi, mid, lo, lo, mid], color=blue, lw=1.2)
                txt = label(v, s.width)
                if (b - a) / span > 0.012 * max(len(txt), 1):
                    ax.text((a + b) / 2, mid, txt, ha="center", va="center", fontsize=8, family="monospace")
        if s.width == 1:
            for (_, _, v), (a2, _, v2) in zip(segs, segs[1:]):
                if v in ("0", "1") and v2 in ("0", "1") and v != v2:
                    ax.plot([a2, a2], [lo, hi], color=green, lw=1.4)
        nm = s.path if names[r] in dup else names[r]
        ticks.append(mid)
        tick_labels.append(nm + ("[%d:0]" % (s.width - 1) if s.width > 1 else ""))
    ax.set_yticks(ticks)
    ax.set_yticklabels(tick_labels, family="monospace", fontsize=9)
    ax.set_ylim(-0.1, rows + 0.05)
    ax.set_xlim(t0, t1)
    unit, k = display_unit(t0, t1, ts_sec)
    from matplotlib.ticker import FuncFormatter
    ax.xaxis.set_major_formatter(FuncFormatter(lambda x, _p: fmt(x * k)))
    ax.set_xlabel("time (%s)" % unit)
    ax.grid(axis="x", color="#dddddd", lw=0.6)
    for side in ("top", "right", "left"):
        ax.spines[side].set_visible(False)
    ax.set_title("%s   %s..%s %s" % (os.path.basename(vcd), fmt(t0 * k), fmt(t1 * k), unit), fontsize=10, loc="left")
    fig.tight_layout()
    fig.savefig(out)
    plt.close(fig)


def main(argv=None):
    ap = argparse.ArgumentParser(prog="sim wave", description=__doc__.split("\n")[0])
    ap.add_argument("vcd")
    ap.add_argument("-s", "--signals", default="")
    ap.add_argument("-t", "--time", default="")
    ap.add_argument("-o", "--out", default="")
    a = ap.parse_args(argv)
    if not os.path.isfile(a.vcd):
        die("no such file: %s" % a.vcd)
    if a.vcd.lower().endswith(".fst"):
        die("FST is not supported; dump a .vcd ($dumpfile(\"x.vcd\"))")
    ts_sec, ts_text, vars_, changes, last = parse(a.vcd)
    sigs, cut = pick(vars_, [w.strip() for w in a.signals.split(",") if w.strip()])
    if a.time:
        if ":" not in a.time:
            die("-t needs START:END, e.g. 0:200 or 20ns:120ns")
        s0, s1 = a.time.split(":", 1)
        t0, t1 = parse_time(s0, ts_sec, 0), parse_time(s1, ts_sec, last)
    else:
        t0, t1 = 0, last
    if t1 <= t0:
        die("empty time window %d:%d (the VCD ends at %d)" % (t0, t1, last))
    out = a.out or os.path.splitext(a.vcd)[0] + "_wave.png"
    render(a.vcd, sigs, t0, t1, ts_sec, changes, out)
    print("sim wave: %d signals (%s), window %d..%d in units of %s, VCD ends at %d%s"
          % (len(sigs), ", ".join(s.path for s in sigs), t0, t1, ts_text, last,
             "; only the first %d top-level signals shown, use -s" % MAX_DEFAULT if cut else ""),
          file=sys.stderr)
    print(out)


if __name__ == "__main__":
    main()
