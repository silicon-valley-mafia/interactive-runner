#!/usr/bin/env python3
"""Key numbers of an OpenLane 1 run (R4) - runs inside the OpenLane container (Python 3.6+).

  metrics.py <run dir> <out.json>        print a short summary, write the full JSON
  metrics.py --kdrc-rules <file.lyrdb>   KLayout DRC violations per rule

Sources: reports/metrics.csv (OpenLane's own summary, refreshed by `ol step`), the newest *sta.summary.rpt
(setup / hold worst slack), reports/signoff/kdrc/*.lyrdb (KLayout DRC), results/final (sha256 of GDS/DEF/netlist).
"""
import csv, glob, hashlib, json, os, re, sys, time
import xml.etree.ElementTree as ET

KEYS = [  # (metrics.csv column, label)
    ("flow_status", "status"), ("synth_cell_count", "cells (synth)"), ("TotalCells", "cells (total)"),
    ("DIEAREA_mm^2", "die mm^2"), ("CoreArea_um^2", "core um^2"), ("OpenDP_Util", "placement util %"),
    ("tritonRoute_violations", "router DRC"), ("Magic_violations", "Magic DRC"),
    ("klayout_violations", "KLayout DRC (OpenLane)"), ("lvs_total_errors", "LVS errors"),
    ("pin_antenna_violations", "antenna pins"), ("net_antenna_violations", "antenna nets"),
    ("wns", "setup WNS ns"), ("tns", "setup TNS ns"), ("spef_wns", "setup WNS ns (SPEF)"),
    ("critical_path_ns", "critical path ns"), ("CLOCK_PERIOD", "clock period ns"),
    ("suggested_clock_period", "suggested period ns"), ("wire_length", "wire length um"), ("vias", "vias"),
    ("Peak_Memory_Usage_MB", "peak memory MB"), ("total_runtime", "runtime"),
]


def num(v):
    if v is None:
        return None
    v = v.strip()
    if v in ("", "-1", "-1.0"):
        return None  # OpenLane writes -1 for "not measured"
    try:
        f = float(v)
        return int(f) if f.is_integer() and "." not in v else f
    except ValueError:
        return v


def read_csv(run):
    p = os.path.join(run, "reports", "metrics.csv")
    if not os.path.exists(p):
        return {}
    with open(p, newline="") as f:
        rows = list(csv.DictReader(f))
    return {k.strip(): (v or "").strip() for k, v in rows[-1].items()} if rows else {}


def idx(path):
    m = re.match(r"(\d+)-", os.path.basename(path))
    return int(m.group(1)) if m else -1


def read_sta(run):
    """Newest STA summary: setup / hold worst slack, wns, tns. OpenLane writes reports/*/<n>-*sta.summary.rpt only
    in its final report (and at signoff); mid-run the same summary block is in the STA log logs/*/<n>-*sta*.log."""
    files = glob.glob(os.path.join(run, "reports", "*", "*sta.summary.rpt")) + \
        glob.glob(os.path.join(run, "logs", "*", "*sta*.log"))
    for f in sorted(files, key=lambda p: (idx(p), p.endswith(".rpt"), os.path.getmtime(p)), reverse=True):
        out = parse_sta(f, run)
        if "setup_worst_slack_ns" in out:
            return out
    return {}


def parse_sta(f, run):
    out, mode = {"report": os.path.relpath(f, run)}, None
    for line in open(f, errors="replace"):
        line = line.strip()
        if line.startswith("report_worst_slack -max"):
            mode = "setup"
        elif line.startswith("report_worst_slack -min"):
            mode = "hold"
        elif line.startswith("worst slack") and mode:
            out[mode + "_worst_slack_ns"] = num(line.split()[-1])
            mode = None
        elif re.match(r"^(tns|wns) ", line):
            out[line.split()[0] + "_ns"] = num(line.split()[-1])
    return out


def synth_cells(run):
    """Cell count from the newest yosys stat report (last 'Number of cells' = the top / whole design)."""
    files = glob.glob(os.path.join(run, "reports", "synthesis", "*stat*.rpt"))
    if not files:
        return None
    n = None
    for line in open(max(files, key=lambda p: (idx(p), os.path.getmtime(p))), errors="replace"):
        m = re.search(r"Number of cells:\s+(\d+)", line)
        if m:
            n = int(m.group(1))
    return n


def kdrc_rules(path):
    root = ET.parse(path).getroot()
    desc = {}
    for c in root.iter("category"):
        n = c.find("name")
        if n is not None and n.text:
            d = c.find("description")
            desc[n.text.strip("'")] = (d.text or "").strip() if d is not None else ""
    counts = {}
    items = root.find("items")
    for it in (items if items is not None else []):
        c = it.find("category")
        name = (c.text or "?").strip("'") if c is not None else "?"
        counts[name] = counts.get(name, 0) + 1
    return sorted(counts.items(), key=lambda kv: -kv[1]), desc


def read_kdrc(run):
    reps = glob.glob(os.path.join(run, "reports", "signoff", "kdrc", "*.lyrdb"))
    if not reps:
        return None
    rules, _ = kdrc_rules(reps[0])
    return {"violations": sum(n for _, n in rules), "rules": dict(rules[:30]),
            "report": os.path.relpath(reps[0], run)}


def sha256(p):
    h = hashlib.sha256()
    with open(p, "rb") as f:
        for b in iter(lambda: f.read(1 << 20), b""):
            h.update(b)
    return h.hexdigest()


def artifacts(run):
    out = []
    for pat in ("results/final/gds/*.gds", "results/final/def/*.def", "results/final/verilog/gl/*.v"):
        for p in sorted(glob.glob(os.path.join(run, pat))):
            out.append({"path": os.path.relpath(p, run), "bytes": os.path.getsize(p), "sha256": sha256(p)})
    return out


def main(run, out_json):
    stages = [l.strip() for l in open(os.path.join(run, "ol-stages.txt"))] if os.path.exists(
        os.path.join(run, "ol-stages.txt")) else []
    # OpenLane's own metrics.csv is only meaningful after the report stage (before it, OpenLane marks the run
    # "flow_exceptional_failure"); mid-run numbers come from the STA and synthesis reports instead
    row = read_csv(run) if "report" in stages else {}
    summary = {}
    if not row:
        summary["status"] = "in progress" if stages else "not started"
        summary["cells (synth)"] = synth_cells(run)
    for col, label in KEYS:
        if col in row:
            summary[label] = num(row[col])
    sta = read_sta(run)
    kd = read_kdrc(run)
    res = {"run": os.path.basename(run), "time": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()),
           "stages_done": stages, "summary": summary, "sta": sta, "kdrc": kd, "artifacts": artifacts(run),
           "metrics_csv": row}
    with open(out_json, "w") as f:
        json.dump(res, f, indent=1)
    print("metrics (%s; stages done: %s):" % (os.path.basename(run), " ".join(stages) or "-"))
    for k, v in summary.items():
        if v is not None:
            print("  %-24s %s" % (k, v))
    if sta:
        print("  %-24s setup %s ns, hold %s ns  (%s)" % ("worst slack", sta.get("setup_worst_slack_ns"),
                                                       sta.get("hold_worst_slack_ns"), sta["report"]))
    if kd:
        print("  %-24s %s" % ("KLayout DRC (signoff)", kd["violations"]))
    for a in res["artifacts"]:
        print("  %-24s %s  %d B  sha256 %s" % ("file", a["path"], a["bytes"], a["sha256"]))
    print("  -> %s" % os.path.basename(out_json))


if __name__ == "__main__":
    if sys.argv[1:2] == ["--kdrc-rules"]:
        rules, desc = kdrc_rules(sys.argv[2])
        for name, n in rules[:25]:
            print("  %-22s %6d  %s" % (name, n, desc.get(name, "")[:90]))
        if len(rules) > 25:
            print("  ... %d more rules" % (len(rules) - 25))
    else:
        main(sys.argv[1], sys.argv[2])
