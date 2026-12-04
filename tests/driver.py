#!/usr/bin/env python3
"""End-to-end client for the self-test: acts like an agent on a live session branch (via git).

  python3 tests/driver.py --branch irun/st-host-123 --suite host
Needs GH_TOKEN (contents: write) and GITHUB_REPOSITORY.
"""
import argparse, hashlib, json, os, shutil, subprocess, sys, tempfile, time

FAILS = []


def git(d, *a, check=True):
    r = subprocess.run(["git", "-C", d, *a], capture_output=True, text=True)
    if check and r.returncode:
        raise RuntimeError(f"git {a[0]}: {r.stderr.strip()[-300:]}")
    return r


class Client:
    def __init__(self, branch):
        self.branch = branch
        self.url = f"https://x-access-token:{os.environ['GH_TOKEN']}@github.com/{os.environ['GITHUB_REPOSITORY']}.git"
        self.d = tempfile.mkdtemp()
        git(self.d, "init", "-q", "-b", branch)
        git(self.d, "remote", "add", "origin", self.url)
        git(self.d, "config", "user.name", "irun-selftest")
        git(self.d, "config", "user.email", "41898282+github-actions[bot]@users.noreply.github.com")

    def sync(self):
        if git(self.d, "fetch", "-q", "origin", self.branch, check=False).returncode:
            return False
        git(self.d, "reset", "-q", "--hard", "FETCH_HEAD")
        return True

    def wait_ready(self, timeout=900):
        end = time.time() + timeout
        while time.time() < end:
            if self.sync() and os.path.exists(self.path("status.json")):
                st = self.status()
                if st.get("state") in ("ready", "running"):
                    print("session ready:", json.dumps(st)[:400])
                    return st
            time.sleep(5)
        raise SystemExit("session never became ready")

    def path(self, rel):
        return os.path.join(self.d, rel)

    def status(self):
        with open(self.path("status.json")) as f:
            return json.load(f)

    def put(self, files, msg):
        for _ in range(8):
            self.sync()
            for rel, text in files.items():
                os.makedirs(os.path.dirname(self.path(rel)), exist_ok=True)
                with open(self.path(rel), "w") as f:
                    f.write(text)
            git(self.d, "add", "-A")
            git(self.d, "commit", "-q", "-m", msg)
            if git(self.d, "push", "-q", "origin", f"HEAD:{self.branch}", check=False).returncode == 0:
                return
            time.sleep(2)
        raise RuntimeError("could not push " + msg)

    def wait_out(self, name, timeout=240):
        end = time.time() + timeout
        while time.time() < end:
            self.sync()
            p = self.path(f"out/{name}.json")
            if os.path.exists(p):
                with open(p) as f:
                    res = json.load(f)
                tp = self.path(f"out/{name}.txt")
                txt = open(tp).read() if os.path.exists(tp) else ""  # rejected commands have no .txt
                print(f"--- {name}: {json.dumps(res)[:300]}\n{txt[-600:]}")
                return res, txt
            time.sleep(3)
        raise RuntimeError(f"no result for {name}")

    def run(self, name, script, timeout=240):
        t0 = time.time()
        self.put({f"cmd/{name}": script}, f"cmd {name}")
        res, txt = self.wait_out(name.rsplit(".", 1)[0], timeout)
        print(f"    round trip {time.time() - t0:.0f} s")
        return res, txt


def check(cond, what):
    print(("PASS " if cond else "FAIL ") + what)
    if not cond:
        FAILS.append(what)


def common(c):
    r, t = c.run("001-hello.sh", "echo hello-irun; uname -s; pwd\n")
    check(r["exit"] == 0 and "hello-irun" in t, "basic command")
    r, t = c.run("002-fail.sh", "echo to-stderr >&2; exit 7\n")
    check(r["exit"] == 7 and "to-stderr" in t, "exit code + stderr captured")
    c.run("003-setenv.sh", "echo 'export IR_TEST_KEEP=kept-123' >> \"$IR_ENV\"\n")
    r, t = c.run("004-useenv.sh", "echo got=$IR_TEST_KEEP; echo token=[${GH_TOKEN:-}${GITHUB_TOKEN:-}]\n")
    check("got=kept-123" in t, "IR_ENV persists between commands")
    check("token=[]" in t, "job token hidden from commands")
    r, t = c.run("005-files.sh", "echo report > \"$IR_FILES/report.txt\"; mkdir -p \"$IR_FILES/d\"; date > \"$IR_FILES/d/when.txt\"\n")
    c.sync()
    check(os.path.exists(c.path("files/005-files/report.txt")) and os.path.exists(c.path("files/005-files/d/when.txt")),
          "files exported to files/<name>/")
    r, t = c.run("006-timeout.sh", "echo before; sleep 300\n", timeout=200)
    check(r["timed_out"] and r["seconds"] < 120, "per-command timeout")
    c.put({"cmd/007-long.sh": "for i in $(seq 1 40); do echo tick-$i; sleep 1; done\n"}, "cmd 007")
    seen_live = False
    end = time.time() + 120
    while time.time() < end:
        c.sync()
        if os.path.exists(c.path("out/007-long.json")):
            break
        p = c.path("out/007-long.txt")
        if os.path.exists(p) and "tick-" in open(p).read():
            seen_live = True
            break
        time.sleep(2)
    check(seen_live, "live output while running")
    c.put({"ctl/cancel-007-long": ""}, "cancel 007")
    r, t = c.wait_out("007-long")
    check(r["cancelled"] and r["seconds"] < 39, "cancel a running command")
    time.sleep(6)
    # the cancelled command's shell has .../cmd/007-long.sh in its cmdline; [g] keeps grep from matching itself
    r, t = c.run("007b-after-cancel.sh", "grep -la '007-lon[g][.]sh' /proc/[0-9]*/cmdline 2>/dev/null | wc -l\n")
    check(t.strip().splitlines()[-1].strip() == "0", "cancelled command is really gone (no leftover process)")
    c.put({"ctl/extend-a": "5"}, "extend")
    r, t = c.run("008-py.py", "import sys, os; print('py', sys.version_info[:2], os.getcwd())\n")
    check(r["exit"] == 0 and "py (3," in t, "python command")
    c.sync()
    st = c.status()
    check(st["state"] in ("ready", "running") and st["commands"]["done"] >= 8, "status.json counts commands")
    c.put({"cmd/bad name.sh": "echo x\n"}, "bad name")
    c.wait_out("bad_name.sh.rejected")
    check(True, "bad file name rejected with a result file")


def actives(t):
    """Window titles printed by the `active` action of a .gui command, in order."""
    lines, res = t.splitlines(), []
    for i, l in enumerate(lines):
        if l.strip() == "> active" and i + 1 < len(lines):
            res.append(lines[i + 1].strip())
    return res


def check_png(c, rel, sha):
    c.sync()
    p = c.path(rel)
    ok = os.path.exists(p)
    data = open(p, "rb").read() if ok else b""
    check(ok and data[:8] == b"\x89PNG\r\n\x1a\n" and len(data) > 1000, f"screenshot {rel} is a PNG ({len(data)} bytes)")
    check(hashlib.sha256(data).hexdigest() == sha, f"screenshot {rel} sha256 matches out/*.json")


def suite_gui(c):
    gui = ("run xterm -xrm 'XTerm*allowTitleOps: false' -T term-one -geometry 70x16+40+40\nwaitfor term-one\n"
           "run xterm -xrm 'XTerm*allowTitleOps: false' -T term-two -geometry 70x16+700+420\nwaitfor term-two\nwait 1\nactive\n"
           "key alt+Tab\nwait 1\nactive\nwindows\n")
    r, t = c.run("020-apps.gui", gui)
    a = actives(t)
    check(r["exit"] == 0 and len(a) == 2, f"gui actions ran (active titles {a})")
    check(len(a) == 2 and a[0] == "term-two" and a[1] == "term-one", "Alt+Tab switches the active window")
    check("active window: term-one)" in t, "screenshot line names the active window (caption)")
    shot = {f["path"]: f for f in r["files"]}.get("screen.png")
    check(bool(shot) and "skipped" not in shot, "automatic screenshot exported")
    if shot:
        check_png(c, "files/020-apps/screen.png", shot["sha256"])
    r, t = c.run("021-type.gui", "focus term-one\nclick 200 150\ntype echo typed-ok > /tmp/irun-typed.txt\nkey Return\nwait 1\nmouse\n")
    check("x:200 y:150" in t, "mouse click position")
    r, t = c.run("022-typed.sh", "cat /tmp/irun-typed.txt\n")
    check("typed-ok" in t, "keyboard typing reached the application")
    r, t = c.run("023-cli.sh", "irun-gui shot half.png 50% && irun-gui windows\n")
    half = {f["path"]: f for f in r["files"]}.get("half.png")
    check(r["exit"] == 0 and bool(half) and "term-one" in t, "irun-gui on PATH for commands (scaled shot + window list)")


def suite_host(c):
    r, t = c.run("010-profile.sh", "echo profile=$IR_EXAMPLE_PROFILE setup=$IR_TEST_SETUP_RAN\n")
    check("profile=example-ok" in t, "profile setup exported env")
    check("setup=yes" in t, "caller setup exported env")
    r, t = c.run("011-hook.sh", "echo hooked\n")
    check("[example exec hook] 011-hook" in t, "profile exec hook wraps commands")
    suite_gui(c)
    r, t = c.run("012-nocred.sh", "git config --get-regexp 'http.*extraheader' && echo HAS-CRED || echo no-cred\n")
    check("no-cred" in t and "HAS-CRED" not in t, "checkout stores no job token")


def suite_container(c):
    r, t = c.run("010-inside.sh", "cat /etc/os-release | head -2; echo marker > /root/persist.txt; python3 -V\n")
    check(r["exit"] == 0 and "Python 3.12" in t, "runs inside the image")
    r, t = c.run("011-persist.sh", "cat /root/persist.txt\n")
    check("marker" in t, "container state persists between commands (long-lived container)")
    r, t = c.run("012-workspace.sh", "ls README* tests >/dev/null && echo workspace-visible\n")
    check("workspace-visible" in t, "caller checkout mounted at the same path")
    r, t = c.run("013-isolated.sh", "test -e \"$IR_BRANCH_DIR/.git\" && echo SEES-GIT || echo isolated\n")
    check("isolated" in t and "SEES-GIT" not in t, "container cannot see the worker's git dir (token)")
    r, t = c.run("014-display.sh", "echo display=$DISPLAY; ls /tmp/.X11-unix\n")
    check("display=:99" in t and "X99" in t, "container sees the virtual screen (DISPLAY + X socket)")
    r, t = c.run("015-host.gui", "run xterm -xrm 'XTerm*allowTitleOps: false' -T ctr-session\nwaitfor ctr-session\nactive\n")
    check(actives(t) == ["ctr-session"], ".gui commands run on the runner in container mode")


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--branch", required=True)
    ap.add_argument("--suite", choices=["host", "container"], required=True)
    a = ap.parse_args()
    c = Client(a.branch)
    c.wait_ready()
    try:
        common(c)
        {"host": suite_host, "container": suite_container}[a.suite](c)
    finally:
        c.put({"ctl/STOP": ""}, "STOP")
        end = time.time() + 120
        while time.time() < end:
            c.sync()
            if c.status().get("state") == "ended":
                break
            time.sleep(3)
        st = c.status()
        check(st.get("state") == "ended" and st.get("reason") == "STOP", "STOP ends the session")
        shutil.rmtree(c.d, ignore_errors=True)
    print(f"\n{len(FAILS)} failure(s)" + (": " + "; ".join(FAILS) if FAILS else ""))
    sys.exit(1 if FAILS else 0)


if __name__ == "__main__":
    main()
