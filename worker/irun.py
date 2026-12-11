#!/usr/bin/env python3
"""Interactive runner worker (Python 3 stdlib only).

Watches a session branch for command files, runs them, commits the output back.
Protocol: docs/PROTOCOL.md. Customization hooks: docs/CUSTOMIZE.md.

Session branch (orphan, control files only):
  cmd/<name>.<ext>     written by the client; each runs once, in sorted order
  ctl/STOP             end the session
  ctl/cancel-<name>    stop the running command <name>
  ctl/extend-<any>     file content = extra minutes (each file applied once)
  out/<name>.txt       output (stdout+stderr, tail), refreshed while it runs
  out/<name>.json      result: exit, seconds, timed_out, cancelled, files ...
  files/<name>/...     files the command put in $IR_FILES
  status.json          session state (runner heartbeat)
"""
import calendar, fnmatch, hashlib, json, os, re, shutil, signal, subprocess, sys, time

SCHEMA = 1
NAME_RE = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._-]{0,99}$")
# Never committed from $IR_FILES: PDK / foundry kit files (licences often forbid redistribution) and layouts.
# Override with IR_FILES_DENY (comma-separated globs, matched case-insensitively on the file name); "none" = off.
DEFAULT_DENY = ("*.lib,*.lib.gz,*.lef,*.tlef,*.gds,*.gds2,*.gdsii,*.gds.gz,*.oas,*.oasis,*.mag,*.spice,*.spi,*.sp,"
                "*.cdl,*.lyp,*.lyt,*.lydrc,*.lylvs,*.drc,*.lvs,*.rul,*.rules,*.tech,*.tf,*.itf,*.captbl,"
                "*.rcx,*.nxtgrd,*.tch,*.db,*.odb,*.def,*.def.gz,*.v.gz")


def now():
    return time.time()


def iso(t):
    return time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime(t))


def parse_iso(s):
    return calendar.timegm(time.strptime(s, "%Y-%m-%dT%H:%M:%SZ"))


def env_int(name, default):
    v = os.environ.get(name, "")
    try:
        return int(float(v)) if v.strip() else default
    except ValueError:
        return default


# ---------------------------------------------------------------- transports
class LocalTransport:
    """Branch = a plain folder (tests, or a machine where the client writes the folder directly)."""

    def __init__(self, path):
        self.path = path

    def open(self):
        existed = os.path.isdir(self.path)
        os.makedirs(self.path, exist_ok=True)
        return existed

    def pull(self):
        return True

    def push(self, message):
        return True


class GitTransport:
    """Branch on a GitHub repo. The client writes cmd/ + ctl/, the runner writes out/ files/ status.json
    README.md, so rebases never conflict."""

    def __init__(self, path, url, branch, log):
        self.path, self.url, self.branch, self.log = path, url, branch, log

    def git(self, *args, check=True):
        r = subprocess.run(["git", "-C", self.path, *args], capture_output=True, text=True)
        if check and r.returncode != 0:
            raise RuntimeError(f"git {' '.join(args[:2])} failed: {r.stderr.strip()[-300:]}")
        return r

    def open(self):
        shutil.rmtree(self.path, ignore_errors=True)
        os.makedirs(self.path)
        self.git("init", "--quiet", "-b", self.branch)
        self.git("remote", "add", "origin", self.url)
        self.git("config", "user.name", "github-actions[bot]")
        self.git("config", "user.email", "41898282+github-actions[bot]@users.noreply.github.com")
        exists = self.git("ls-remote", "--exit-code", "--heads", "origin", self.branch, check=False).returncode == 0
        if exists:
            self.git("fetch", "--quiet", "origin", self.branch)
            self.git("reset", "--quiet", "--hard", "FETCH_HEAD")
        return exists

    def pull(self):
        if self.git("fetch", "--quiet", "origin", self.branch, check=False).returncode != 0:
            return False
        r = self.git("rebase", "--quiet", "FETCH_HEAD", check=False)
        if r.returncode != 0:
            self.git("rebase", "--abort", check=False)
            self.log("rebase failed, resetting to the remote branch: " + r.stderr.strip()[-200:])
            self.git("reset", "--quiet", "--hard", "FETCH_HEAD")
        return True

    def push(self, message):
        self.git("add", "-A")
        if self.git("diff", "--cached", "--quiet", check=False).returncode == 0:
            return True
        self.git("commit", "--quiet", "-m", message)
        for i in range(6):
            if self.git("push", "--quiet", "origin", f"HEAD:{self.branch}", check=False).returncode == 0:
                return True
            self.pull()
            time.sleep(1 + i)
        self.log(f"::warning::could not push: {message}")
        return False


# ---------------------------------------------------------------- worker
class Worker:
    def __init__(self, transport, cfg, log=print):
        self.t, self.c, self.log = transport, cfg, log
        self.b = transport.path  # branch checkout
        self.state = cfg["state_dir"]
        os.makedirs(self.state, exist_ok=True)
        self.env_file = os.path.join(self.state, "env.sh")
        if not os.path.exists(self.env_file):
            with open(self.env_file, "w") as f:
                f.write("# sourced before every .sh command; append `export X=...` to keep values\n")
        self.started = now()
        self.deadline = self.started + cfg["session_minutes"] * 60
        self.hard_deadline = self.started + cfg["hard_minutes"] * 60
        self.last_activity = self.started
        self.applied_ctl = set()
        self.done = 0
        self.last = None
        self.running = None
        self.reason = None
        self.res = {"mem_used_peak_gb": None, "disk_free_min_gb": None}
        self.sample()

    def sample(self):
        """Track session peaks: memory in use on the machine (all processes, containers included), lowest free disk."""
        m = mem_used_gb()
        if m is not None and (self.res["mem_used_peak_gb"] is None or m > self.res["mem_used_peak_gb"]):
            self.res["mem_used_peak_gb"] = m
        try:
            d = round(shutil.disk_usage(self.c["workdir"]).free / 2**30, 1)
        except OSError:
            d = None
        if d is not None and (self.res["disk_free_min_gb"] is None or d < self.res["disk_free_min_gb"]):
            self.res["disk_free_min_gb"] = d

    def p(self, *parts):
        return os.path.join(self.b, *parts)

    def ends_by(self):
        return min(self.deadline, self.hard_deadline)

    def write_status(self, state):
        idle = self.c["idle_minutes"]
        st = {
            "schema": SCHEMA, "session": self.c["session"], "branch": self.c["branch"], "state": state,
            "reason": self.reason, "run": self.c.get("run_url"), "profile": self.c.get("profile"),
            "image": self.c.get("image"), "workdir": self.c["workdir"],
            "started": iso(self.started), "ends_by": iso(self.ends_by()),
            "idle_ends_by": iso(self.last_activity + idle * 60) if idle > 0 else None,
            "poll_seconds": self.c["poll_s"], "live_output_seconds": self.c["live_s"],
            "command_timeout_s": self.c["cmd_timeout"],
            "commands": {"done": self.done, "running": self.running, "last": self.last},
            "ssh": self.c.get("ssh"), "runner": self.c.get("runner_info"), "resources": dict(self.res),
            "gui": self.c.get("gui"), "private_source": self.c.get("private_source"),
            "updated": iso(now()),
        }
        with open(self.p("status.json"), "w") as f:
            json.dump(st, f, indent=1)

    def pending(self):
        d = self.p("cmd")
        if not os.path.isdir(d):
            return []
        out, seen = [], set()
        for f in sorted(os.listdir(d)):
            full = os.path.join(d, f)
            if not os.path.isfile(full) or f.startswith(".") or f == "STOP":
                continue
            stem = f.rsplit(".", 1)[0] if "." in f else f
            if os.path.exists(self.p("out", stem + ".json")):
                seen.add(stem)
                continue
            if not NAME_RE.match(f) or not NAME_RE.match(stem):
                self.reject(None, f, "bad file name (use A-Z a-z 0-9 . _ -, start with a letter or digit)")
                continue
            if stem in seen:
                self.reject(stem + ".dup", f, f"duplicate command name {stem!r}")
                continue
            seen.add(stem)
            out.append((stem, f))
        return out

    def reject(self, stem, f, why):
        stem = stem or (re.sub(r"[^A-Za-z0-9._-]", "_", f).lstrip("._-")[:90] or "bad") + ".rejected"
        if os.path.exists(self.p("out", stem + ".json")):
            return
        os.makedirs(self.p("out"), exist_ok=True)
        with open(self.p("out", stem + ".json"), "w") as o:
            json.dump({"name": stem, "file": f, "exit": None, "error": why, "finished": iso(now())}, o, indent=1)
        self.log(f"rejected cmd/{f}: {why}")
        self.t.push(f"out: cmd/{f} rejected ({why})")

    def stop_requested(self):
        return os.path.exists(self.p("ctl", "STOP")) or os.path.exists(self.p("cmd", "STOP"))

    def controls(self):
        """Apply ctl/extend-* files. Returns 'stop' when a STOP file exists."""
        if self.stop_requested():
            return "stop"
        d = self.p("ctl")
        if os.path.isdir(d):
            for f in sorted(os.listdir(d)):
                if f.startswith("extend") and f not in self.applied_ctl:
                    self.applied_ctl.add(f)
                    try:
                        with open(os.path.join(d, f)) as fh:
                            mins = float(fh.read().strip() or "30")
                    except (ValueError, OSError):
                        mins = 30
                    mins = max(0.0, min(mins, 360.0))
                    self.deadline = max(self.deadline, now()) + mins * 60
                    self.last_activity = now()
                    self.log(f"extended by {mins:g} min (ctl/{f}); ends by {iso(self.ends_by())}")
        return None

    def cancel_requested(self, stem):
        return os.path.exists(self.p("ctl", "cancel-" + stem)) or self.stop_requested()

    def tail_to(self, src, dst):
        cap = self.c["out_max_kb"] * 1024
        size = os.path.getsize(src) if os.path.exists(src) else 0
        with open(dst, "wb") as o:
            if size > cap:
                o.write(f"[output truncated: last {cap} of {size} bytes]\n".encode())
            if size:
                with open(src, "rb") as i:
                    i.seek(max(0, size - cap))
                    o.write(i.read())
        return size, size > cap

    def command_argv(self, script):
        if script.lower().endswith(".gui"):  # GUI actions run on the runner (the screen lives there), never hooked
            return ["bash", GUI_SH, "--file", script]
        hook = self.c.get("exec_hook")
        if hook:
            return ["bash", hook, script]
        return default_argv(script, self.env_file, self.c, os.environ)

    def run_one(self, stem, fname):
        work = os.path.join(self.state, "cmd")
        os.makedirs(work, exist_ok=True)
        script = os.path.join(work, fname)
        shutil.copyfile(self.p("cmd", fname), script)
        os.chmod(script, 0o755)
        files_dir = os.path.join(self.state, "files", stem)
        shutil.rmtree(files_dir, ignore_errors=True)
        os.makedirs(files_dir)
        log_path = os.path.join(self.state, "out-" + stem + ".log")
        env = dict(os.environ, IR_CMD_NAME=stem, IR_CMD_FILE=script, IR_FILES=files_dir, IR_ENV=self.env_file,
                   IR_WORKDIR=self.c["workdir"], IR_SESSION=self.c["session"], IR_STATE=self.state)
        for k in self.c.get("hide_env", []):
            env.pop(k, None)
        copied = sync_inputs(self.p("in"), self.c["workdir"])
        if copied:
            self.log(f"in/: {copied} file(s) copied to the work directory")
        self.running = stem
        self.write_status("running")
        os.makedirs(self.p("out"), exist_ok=True)
        with open(self.p("out", stem + ".txt"), "w") as o:
            o.write("[running]\n")
        self.t.push(f"run: {stem}")
        self.log(f"running cmd/{fname}")
        t0 = now()
        timed_out = cancelled = False
        with open(log_path, "wb") as lf:
            try:
                proc = subprocess.Popen(self.command_argv(script), cwd=self.c["workdir"], env=env, stdout=lf,
                                        stderr=subprocess.STDOUT, stdin=subprocess.DEVNULL, start_new_session=True)
            except OSError as e:
                lf.write(f"[could not start: {e}]\n".encode())
                proc = None
            if proc:
                next_poll = now() + self.c["poll_s"]
                next_live = now() + self.c["live_s"] if self.c["live_s"] > 0 else float("inf")
                reap = reaper(proc)
                while reap() is None:
                    time.sleep(0.2)
                    self.sample()
                    t = now()
                    if t - t0 > self.c["cmd_timeout"] or t >= self.ends_by():
                        timed_out = True
                        break
                    if t >= next_poll:
                        next_poll = t + self.c["poll_s"]
                        self.t.pull()
                        self.controls()  # extensions apply while busy
                        if self.cancel_requested(stem):
                            cancelled = True
                            break
                    if t >= next_live:
                        next_live = t + self.c["live_s"]
                        lf.flush()
                        self.tail_to(log_path, self.p("out", stem + ".txt"))
                        self.write_status("running")
                        self.t.push(f"live: {stem} ({int(t - t0)} s)")
                if reap() is None:
                    container_kill(self.c, self.state, stem)  # no-op on the host
                    kill_tree(proc, reap)
        rc = proc.returncode if proc else 127
        ru = getattr(proc, "irun_rusage", None)
        # peak RSS of the command's process tree (largest waited-for process, Linux KB). In container mode the
        # command runs inside the container, so only status.json resources.mem_used_peak_gb is meaningful.
        peak = round(ru.ru_maxrss / 1024, 1) if ru and not self.c.get("container") else None
        secs = round(now() - t0, 1)
        size, trunc = self.tail_to(log_path, self.p("out", stem + ".txt"))
        note = f"[timed out after {self.c['cmd_timeout']} s or session end]\n" if timed_out else \
            "[cancelled]\n" if cancelled else ""
        if note:
            with open(self.p("out", stem + ".txt"), "a") as o:
                o.write(note)
        files = self.collect_files(stem, files_dir)
        res = {"name": stem, "file": fname, "exit": rc, "seconds": secs, "started": iso(t0), "finished": iso(now()),
               "timed_out": timed_out, "cancelled": cancelled, "output_bytes": size, "output_truncated": trunc,
               "peak_rss_mb": peak, "files": files}
        with open(self.p("out", stem + ".json"), "w") as o:
            json.dump(res, o, indent=1)
        os.remove(log_path)
        self.done += 1
        self.last, self.running = stem, None
        self.last_activity = now()
        self.write_status("ready")
        self.t.push(f"out: {stem} (exit {rc})")
        self.log(f"cmd/{fname}: exit {rc} in {secs} s")
        return res

    def collect_files(self, stem, files_dir):
        cap, total_cap = self.c["file_max_kb"] * 1024, self.c["files_total_mb"] * 1024 * 1024
        listed, total = [], 0
        dest = self.p("files", stem)
        shutil.rmtree(dest, ignore_errors=True)
        for root, _, names in os.walk(files_dir):
            for n in sorted(names):
                full = os.path.join(root, n)
                rel = os.path.relpath(full, files_dir)
                if os.path.islink(full):
                    listed.append({"path": rel, "skipped": "symlink"})
                    continue
                size = os.path.getsize(full)
                digest = sha256_file(full)
                if denied(n, self.c.get("files_deny", DEFAULT_DENY)):
                    listed.append({"path": rel, "bytes": size, "sha256": digest,
                                   "skipped": "denied (PDK/foundry or layout file type; see IR_FILES_DENY)"})
                    continue
                if digest in self.c.get("private_hashes", ()):  # a copy of a kit file, whatever its name
                    listed.append({"path": rel, "bytes": size, "sha256": digest,
                                   "skipped": "denied (identical to a private-source file)"})
                    continue
                if size > cap or total + size > total_cap:
                    listed.append({"path": rel, "bytes": size, "sha256": digest, "skipped": "too large"})
                    continue
                os.makedirs(os.path.dirname(os.path.join(dest, rel)), exist_ok=True)
                shutil.copyfile(full, os.path.join(dest, rel))
                total += size
                listed.append({"path": rel, "bytes": size, "sha256": digest})
        return listed

    def check_busy(self):
        try:
            with open(self.p("status.json")) as f:
                old = json.load(f)
            age = now() - parse_iso(old.get("updated", ""))
        except Exception:
            return
        if old.get("state") in ("ready", "running") and age < self.c["busy_s"]:
            self.reason = "busy"
            raise SystemExit(f"session {self.c['session']} is still served by another runner "
                             f"(status.json updated {int(age)} s ago). Use another session name, or wait.")

    def run(self):
        existed = self.t.open()
        if existed and os.path.exists(self.p("status.json")):
            self.check_busy()
            self.log(f"resuming session branch {self.c['branch']} (commands that have out/<name>.json are skipped)")
        for d in ("cmd", "out", "ctl"):
            os.makedirs(self.p(d), exist_ok=True)
            keep = self.p(d, ".keep")
            if not os.path.exists(keep):
                open(keep, "w").close()
        with open(self.p("README.md"), "w") as f:
            f.write(session_readme(self.c))
        if os.path.isdir(self.p("ctl")):  # extend files of an earlier session do not count again
            self.applied_ctl.update(f for f in os.listdir(self.p("ctl")) if f.startswith("extend"))
        for d in ("ctl", "cmd"):  # a STOP from an earlier session must not end this one
            if os.path.exists(self.p(d, "STOP")):
                os.remove(self.p(d, "STOP"))
        self.write_status("ready")
        self.t.push(f"session {self.c['session']} ready")
        self.log(f"session ready on branch {self.c['branch']} until {iso(self.ends_by())}")
        last_beat = now()
        while True:
            t = now()
            if t >= self.ends_by():
                self.reason = "time limit"
                break
            if self.c["idle_minutes"] > 0 and t >= self.last_activity + self.c["idle_minutes"] * 60:
                self.reason = f"idle for {self.c['idle_minutes']} min"
                break
            self.sample()
            self.t.pull()
            if self.controls() == "stop":
                self.reason = "STOP"
                break
            work = self.pending()
            for stem, f in work:
                self.run_one(stem, f)
                if self.controls() == "stop" or now() >= self.ends_by():
                    break
            if work:
                last_beat = now()
                continue  # look again at once: more commands may have arrived
            if now() - last_beat >= self.c["heartbeat_s"]:
                self.write_status("ready")
                self.t.push("heartbeat")
                last_beat = now()
            time.sleep(self.c["poll_s"])
        self.write_status("ended")
        self.t.push(f"session {self.c['session']} ended ({self.reason})")
        self.log(f"session ended: {self.reason}")
        return self.reason


def reaper(proc):
    """Non-blocking reap via wait4 so the command's resource usage (peak RSS) is kept on proc.irun_rusage."""
    def reap():
        if proc.returncode is not None:
            return proc.returncode
        try:
            pid, status, ru = os.wait4(proc.pid, os.WNOHANG)
        except ChildProcessError:
            proc.returncode = proc.returncode if proc.returncode is not None else -1
            return proc.returncode
        if pid == 0:
            return None
        proc.returncode = os.waitstatus_to_exitcode(status)
        proc.irun_rusage = ru
        return proc.returncode
    return reap


def kill_tree(proc, reap=None):
    reap = reap or proc.poll
    try:
        os.killpg(proc.pid, signal.SIGTERM)
    except ProcessLookupError:
        pass  # group already gone; still reap below
    end = now() + 10
    while reap() is None and now() < end:
        time.sleep(0.1)
    if reap() is None:
        try:
            os.killpg(proc.pid, signal.SIGKILL)
        except ProcessLookupError:
            pass
        while reap() is None:
            time.sleep(0.05)


def sha256_file(path):
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for chunk in iter(lambda: f.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


def denied(name, patterns):
    if not patterns or patterns.strip().lower() == "none":
        return False
    low = name.lower()
    return any(fnmatch.fnmatch(low, p.strip().lower()) for p in patterns.split(",") if p.strip())


def sync_inputs(src, dst):
    """Copy the session branch's in/ folder into the work directory before a command (docs/PRIVACY.md): agents send
    design files there instead of committing them to the repo's main branch, so they vanish with the session branch.
    Sub-folders are kept; existing files are overwritten; symlinks and paths leaving dst are skipped. Returns the count."""
    if not os.path.isdir(src):
        return 0
    base = os.path.realpath(dst)
    n = 0
    for root, dirs, names in os.walk(src):
        dirs[:] = [d for d in dirs if not os.path.islink(os.path.join(root, d))]
        rel = os.path.relpath(root, src)
        target = os.path.realpath(os.path.join(base, rel))
        if target != base and not target.startswith(base + os.sep):
            continue
        os.makedirs(target, exist_ok=True)
        for name in names:
            s = os.path.join(root, name)
            if os.path.islink(s) or not os.path.isfile(s):
                continue
            d = os.path.join(target, name)
            if os.path.islink(d):
                os.remove(d)
            shutil.copyfile(s, d)
            n += 1
    return n


def load_hashes(path):
    """sha256 list of the private source (written by ir.sh private): identical files are never exported."""
    if not path or not os.path.exists(path):
        return frozenset()
    with open(path) as f:
        return frozenset(line.split()[0].lower() for line in f if line.strip())


def mem_used_gb():
    try:
        with open("/proc/meminfo") as f:
            kv = {l.split(":")[0]: int(l.split()[1]) for l in f if l.split()[1:2] and l.split()[1].isdigit()}
        return round((kv["MemTotal"] - kv["MemAvailable"]) / 1048576, 2)
    except Exception:
        return None


def interpreter(script):
    base = os.path.basename(script)
    ext = base.rsplit(".", 1)[-1].lower() if "." in base else ""
    return {"sh": "bash", "bash": "bash", "py": "python3", "tcl": "tclsh", "pl": "perl"}.get(ext)


HIDDEN = ("GH_TOKEN", "GITHUB_TOKEN", "IR_GIT_URL", "ACTIONS_RUNTIME_TOKEN", "ACTIONS_ID_TOKEN_REQUEST_TOKEN",
          "PRIVATE_TOKEN")
GUI_SH = os.path.join(os.path.dirname(os.path.abspath(__file__)), "gui.sh")


def default_argv(script, env_file, cfg, env=None):
    """Run on the host, or inside the session's long-lived container (cfg['container']).
    In a container every IR_* variable of `env` is passed through (profiles export settings that way)."""
    interp = interpreter(script)
    if interp == "bash":
        argv = ["bash", "-c", '. "$1"; . "$2"', "irun", env_file, script]
    elif interp:  # every command type gets the $IR_ENV values (POSIX sh sources the file, then execs)
        argv = ["sh", "-c", '. "$1"; shift; exec "$@"', "irun", env_file, interp, script]
    else:
        argv = ["sh", "-c", '. "$1"; shift; exec "$@"', "irun", env_file, script]
    c = cfg.get("container")
    if c:
        cli = cfg.get("container_cli") or "docker"
        keys = {"IR_CMD_NAME", "IR_CMD_FILE", "IR_FILES", "IR_ENV", "IR_WORKDIR", "IR_SESSION", "IR_STATE"}
        keys.update(k for k in (env or {}) if k.startswith("IR_") and k not in HIDDEN)
        env_args = []
        for k in sorted(keys):
            env_args += ["-e", k]
        # Killing the `exec` client does not stop the process inside the container, so the command runs in its
        # own session/process group (setsid, or python3/perl fallback) and records the group id; container_kill()
        # ends that group. (dash ignores `set -m` without a tty, so job control is not used.)
        return [cli, "exec", "-i", "-w", cfg["workdir"]] + env_args + [c, "sh", "-c", WRAP, "irun-wrap"] + argv
    return argv


WRAP = ('if command -v setsid >/dev/null 2>&1; then setsid "$@" & '
        'elif command -v python3 >/dev/null 2>&1; then '
        'python3 -c "import os,sys; os.setsid(); os.execvp(sys.argv[1], sys.argv[1:])" "$@" & '
        'elif command -v perl >/dev/null 2>&1; then perl -e "use POSIX; POSIX::setsid(); exec @ARGV" "$@" & '
        'else "$@" & fi; '
        'echo $! > "$IR_STATE/pid-$IR_CMD_NAME"; wait $!')


def container_kill(cfg, state_dir, stem):
    """Stop the process group of command <stem> inside the session container (TERM, then KILL)."""
    c = cfg.get("container")
    if not c:
        return
    cli = cfg.get("container_cli") or "docker"
    pidfile = os.path.join(state_dir, "pid-" + stem)
    # group kill; if the command is not a group leader (no setsid/python3/perl in the image) kill the pid only.
    # No `--`: dash's kill builtin rejects it (then only the leader died and children survived).
    script = ('p=$(cat "$1" 2>/dev/null) || exit 0; '
              'kill -TERM -"$p" 2>/dev/null || kill -TERM "$p" 2>/dev/null || exit 0; '
              'i=0; while { kill -0 -"$p" || kill -0 "$p"; } 2>/dev/null && [ $i -lt 20 ]; do sleep 0.5; i=$((i+1)); done; '
              'kill -KILL -"$p" 2>/dev/null; kill -KILL "$p" 2>/dev/null; exit 0')
    try:
        subprocess.run([cli, "exec", c, "sh", "-c", script, "irun-kill", pidfile], timeout=30,
                       stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    except (OSError, subprocess.TimeoutExpired):
        pass


def session_readme(c):
    return f"""# Interactive runner session `{c['session']}`

Commit a script to `cmd/` and the runner runs it within ~{c['poll_s']} s.
Protocol: https://github.com/silicon-valley-mafia/interactive-runner/blob/main/docs/PROTOCOL.md

| path | written by | meaning |
|---|---|---|
| `cmd/<name>.sh` / `.py` / any executable | you | runs once, in sorted order, cwd = `{c['workdir']}` |
| `out/<name>.txt` | runner | output (refreshed every {c['live_s']} s while running) |
| `out/<name>.json` | runner | exit, seconds, timed_out, cancelled, files |
| `files/<name>/` | runner | files the command copied into `$IR_FILES` |
| `ctl/STOP` | you | end the session |
| `ctl/cancel-<name>` | you | stop the running command |
| `ctl/extend-<anything>` | you | content = extra minutes |
| `status.json` | runner | state, deadline, running command |

`.sh` commands source `$IR_ENV` first: `echo 'export X=1' >> "$IR_ENV"` keeps X for later commands.
"""


def runner_info():
    info = {"os": sys.platform, "cpus": os.cpu_count()}
    try:
        with open("/proc/meminfo") as f:
            mem = [l for l in f if l.startswith("MemTotal")][0].split()[1]
        info["mem_gb"] = round(int(mem) / 1048576, 1)
    except Exception:
        pass
    try:
        info["disk_free_gb"] = round(shutil.disk_usage("/").free / 2**30, 1)
    except Exception:
        pass
    return info


def config_from_env():
    run_url = None
    if os.environ.get("GITHUB_RUN_ID"):
        run_url = (f"{os.environ.get('GITHUB_SERVER_URL', 'https://github.com')}/{os.environ.get('GITHUB_REPOSITORY')}"
                   f"/actions/runs/{os.environ['GITHUB_RUN_ID']}")
    session = os.environ.get("IR_SESSION") or \
        f"{os.environ.get('GITHUB_RUN_ID', 'local')}-{os.environ.get('GITHUB_RUN_ATTEMPT', '1')}"
    if not NAME_RE.match(session):
        raise SystemExit("session name may only use A-Z a-z 0-9 . _ - (max 100)")
    ssh_file = os.environ.get("IR_SSH_FILE", "")
    return {
        "session": session,
        "branch": os.environ.get("IR_BRANCH") or (os.environ.get("IR_BRANCH_PREFIX") or "irun/") + session,
        "workdir": os.path.abspath(os.environ.get("IR_WORKDIR") or "."),
        "state_dir": os.environ.get("IR_STATE") or os.path.join(os.environ.get("RUNNER_TEMP", "/tmp"), "irun-state"),
        "session_minutes": env_int("IR_SESSION_MINUTES", 60),
        "hard_minutes": env_int("IR_HARD_MINUTES", 340),
        "idle_minutes": env_int("IR_IDLE_MINUTES", 30),
        "cmd_timeout": env_int("IR_CMD_TIMEOUT", 1800),
        "poll_s": max(2, env_int("IR_POLL_S", 10)),
        "live_s": env_int("IR_LIVE_S", 60),
        "heartbeat_s": env_int("IR_HEARTBEAT_S", 300),
        "busy_s": env_int("IR_BUSY_S", 900),
        "out_max_kb": env_int("IR_OUT_MAX_KB", 1024),
        "file_max_kb": env_int("IR_FILE_MAX_KB", 5120),
        "files_total_mb": env_int("IR_FILES_TOTAL_MB", 25),
        "files_deny": os.environ.get("IR_FILES_DENY") or DEFAULT_DENY,
        "exec_hook": os.environ.get("IR_EXEC_HOOK") or None,
        "container": os.environ.get("IR_CONTAINER") or None,
        "container_cli": os.environ.get("IR_CONTAINER_CLI") or None,
        "image": os.environ.get("IR_IMAGE") or None,
        "profile": os.environ.get("IR_PROFILE") or None,
        "ssh": open(ssh_file).read().strip() if ssh_file and os.path.exists(ssh_file) else None,
        "run_url": run_url,
        "runner_info": runner_info(),
        "hide_env": list(HIDDEN),
        "gui": ({"display": os.environ.get("DISPLAY"), "size": os.environ.get("IR_GUI_SIZE")}
                if os.environ.get("IR_GUI") == "on" else None),
        "private_source": ({"repo": os.environ.get("IR_PRIVATE_REPO"), "commit": os.environ.get("IR_PRIVATE_COMMIT"),
                            "dir": os.environ.get("IR_PRIVATE_DIR")} if os.environ.get("IR_PRIVATE_DIR") else None),
        "private_hashes": load_hashes(os.environ.get("IR_PRIVATE_HASHES")),
    }


def exec_default(script):
    """For exec hooks: `python3 "$IR_HOME/worker/irun.py" --exec-default "$1"` = the normal behaviour."""
    cfg = {"container": os.environ.get("IR_CONTAINER") or None, "container_cli": os.environ.get("IR_CONTAINER_CLI"),
           "workdir": os.environ.get("IR_WORKDIR") or os.getcwd()}
    argv = default_argv(script, os.environ.get("IR_ENV", "/dev/null"), cfg, os.environ)
    sys.stdout.flush()
    os.execvp(argv[0], argv)


def main():
    if sys.argv[1:2] == ["--exec-default"] and len(sys.argv) == 3:
        return exec_default(sys.argv[2])
    cfg = config_from_env()
    branch_dir = os.environ.get("IR_BRANCH_DIR") or os.path.join(os.path.dirname(cfg["state_dir"]), "irun-branch")
    if os.environ.get("IR_TRANSPORT", "git") == "local":
        t = LocalTransport(branch_dir)
    else:
        url = os.environ.get("IR_GIT_URL")
        if not url:
            tok = os.environ.get("GH_TOKEN") or os.environ.get("GITHUB_TOKEN")
            if not tok:
                raise SystemExit("GH_TOKEN with contents: write is required")
            url = f"https://x-access-token:{tok}@github.com/{os.environ['GITHUB_REPOSITORY']}.git"
        t = GitTransport(branch_dir, url, cfg["branch"], print)
    reason = Worker(t, cfg).run()
    out = os.environ.get("GITHUB_OUTPUT")
    if out:
        with open(out, "a") as f:
            f.write(f"reason={reason}\n")


if __name__ == "__main__":
    main()
