"""Unit tests for worker/irun.py (no git needed: LocalTransport). Run: python3 -m unittest discover tests"""
import hashlib, json, os, shutil, sys, tempfile, threading, time, unittest

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "worker"))
import irun  # noqa: E402


def cfg(tmp, **kw):
    c = {
        "session": "t1", "branch": "irun/t1", "workdir": os.path.join(tmp, "work"), "state_dir": os.path.join(tmp, "state"),
        "session_minutes": 2, "hard_minutes": 5, "idle_minutes": 0, "cmd_timeout": 30, "poll_s": 0.2, "live_s": 0,
        "heartbeat_s": 300, "busy_s": 900, "out_max_kb": 1024, "file_max_kb": 5120, "files_total_mb": 25,
        "exec_hook": None, "container": None, "image": None, "profile": None, "ssh": None, "run_url": None,
        "runner_info": {}, "hide_env": ["GH_TOKEN"],
    }
    c.update(kw)
    os.makedirs(c["workdir"], exist_ok=True)
    return c


class Base(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.mkdtemp()
        self.br = os.path.join(self.tmp, "branch")
        self.logs = []

    def tearDown(self):
        shutil.rmtree(self.tmp, ignore_errors=True)

    def put(self, rel, text):
        p = os.path.join(self.br, rel)
        os.makedirs(os.path.dirname(p), exist_ok=True)
        with open(p, "w") as f:
            f.write(text)

    def out(self, name):
        with open(os.path.join(self.br, "out", name + ".json")) as f:
            return json.load(f)

    def txt(self, name):
        with open(os.path.join(self.br, "out", name + ".txt")) as f:
            return f.read()

    def status(self):
        with open(os.path.join(self.br, "status.json")) as f:
            return json.load(f)

    def wait_for(self, rel, timeout=20):
        end = time.time() + timeout
        while time.time() < end:
            if os.path.exists(os.path.join(self.br, rel)):
                return True
            time.sleep(0.05)
        self.fail(f"timed out waiting for {rel}")

    def start(self, **kw):
        self.c = cfg(self.tmp, **kw)
        self.w = irun.Worker(irun.LocalTransport(self.br), self.c, log=self.logs.append)
        self.th = threading.Thread(target=lambda: setattr(self, "reason", self.w.run()), daemon=True)
        self.th.start()
        self.wait_ready()

    def wait_ready(self, timeout=20):
        end = time.time() + timeout
        while time.time() < end:
            try:
                if self.status().get("schema") == irun.SCHEMA:
                    return
            except (OSError, ValueError):
                pass
            time.sleep(0.05)
        self.fail("worker never became ready")

    def stop(self):
        self.put("ctl/STOP", "")
        self.th.join(20)
        self.assertFalse(self.th.is_alive())


class TestBasics(Base):
    def test_commands_run_in_order_once_with_exit_codes(self):
        self.put("cmd/002-b.sh", "echo second; exit 3\n")
        self.put("cmd/001-a.sh", "echo first; pwd\n")
        self.start()
        self.wait_for("out/002-b.json")
        a, b = self.out("001-a"), self.out("002-b")
        self.assertEqual(a["exit"], 0)
        self.assertEqual(b["exit"], 3)
        self.assertLessEqual(a["finished"], b["started"])
        self.assertIn("first", self.txt("001-a"))
        self.assertIn(self.c["workdir"], self.txt("001-a"))  # cwd = workdir
        self.stop()
        self.assertEqual(self.reason, "STOP")
        self.assertEqual(self.status()["state"], "ended")
        self.assertEqual(self.status()["commands"]["done"], 2)

    def test_env_persists_between_sh_commands(self):
        self.start()
        self.put("cmd/001.sh", "echo 'export KEEP=hello42' >> \"$IR_ENV\"\n")
        self.wait_for("out/001.json")
        self.put("cmd/002.sh", "echo value=$KEEP\n")
        self.wait_for("out/002.json")
        self.assertIn("value=hello42", self.txt("002"))
        self.stop()

    def test_python_and_shebang(self):
        self.start()
        self.put("cmd/000.sh", "echo 'export PYV=seen-by-all' >> \"$IR_ENV\"\n")
        self.put("cmd/001.py", "import os, sys; print('py', sys.version_info[0], os.environ.get('PYV'))\n")
        self.put("cmd/002", "#!/bin/sh\necho shebang-ok $PYV\n")
        self.wait_for("out/002.json")
        self.assertIn("py 3 seen-by-all", self.txt("001"))  # $IR_ENV reaches .py commands too
        self.assertIn("shebang-ok seen-by-all", self.txt("002"))
        self.stop()

    def test_workdir_files_persist(self):
        self.start()
        self.put("cmd/001.sh", "echo data > made.txt\n")
        self.wait_for("out/001.json")
        self.put("cmd/002.sh", "cat made.txt\n")
        self.wait_for("out/002.json")
        self.assertIn("data", self.txt("002"))
        self.stop()

    def test_token_hidden_from_commands(self):
        os.environ["GH_TOKEN"] = "secret-xyz"
        try:
            self.start()
            self.put("cmd/001.sh", "echo tok=[$GH_TOKEN]\n")
            self.wait_for("out/001.json")
            self.assertIn("tok=[]", self.txt("001"))
        finally:
            del os.environ["GH_TOKEN"]
        self.stop()


class TestLimits(Base):
    def test_timeout_kills_process_tree(self):
        self.start(cmd_timeout=1)
        marker = os.path.join(self.tmp, "child-alive")
        self.put("cmd/001.sh", f"(sleep 3; touch {marker}) & sleep 30\n")
        self.wait_for("out/001.json")
        r = self.out("001")
        self.assertTrue(r["timed_out"])
        self.assertLess(r["seconds"], 15)
        self.assertIn("[timed out", self.txt("001"))
        time.sleep(3.5)
        self.assertFalse(os.path.exists(marker), "background child survived the kill")
        self.stop()

    def test_cancel(self):
        self.start()
        self.put("cmd/001.sh", "echo started; sleep 30\n")
        self.wait_for("out/001.txt")
        time.sleep(0.5)
        self.put("ctl/cancel-001", "")
        self.wait_for("out/001.json")
        r = self.out("001")
        self.assertTrue(r["cancelled"])
        self.assertLess(r["seconds"], 15)
        self.stop()

    def test_output_tail_truncation(self):
        self.start(out_max_kb=1)
        self.put("cmd/001.py", "print('A'*5000); print('THE-END')\n")
        self.wait_for("out/001.json")
        r, t = self.out("001"), self.txt("001")
        self.assertTrue(r["output_truncated"])
        self.assertIn("THE-END", t)
        self.assertTrue(t.startswith("[output truncated: last 1024 of "), t[:60])
        self.assertLess(len(t), 1200)
        self.stop()

    def test_live_output_while_running(self):
        self.start(live_s=1)
        self.put("cmd/001.sh", "echo early-line; sleep 4; echo late\n")
        end = time.time() + 6
        seen = False
        while time.time() < end and not seen:
            p = os.path.join(self.br, "out", "001.txt")
            if os.path.exists(p) and "early-line" in open(p).read() \
                    and not os.path.exists(os.path.join(self.br, "out", "001.json")):
                seen = True
            time.sleep(0.1)
        self.assertTrue(seen, "partial output was not published while the command ran")
        self.assertEqual(self.status()["commands"]["running"], "001")
        self.wait_for("out/001.json")
        self.stop()

    def test_idle_end(self):
        self.c = cfg(self.tmp, idle_minutes=0.02)  # 1.2 s
        w = irun.Worker(irun.LocalTransport(self.br), self.c, log=self.logs.append)
        t0 = time.time()
        self.assertIn("idle", w.run())
        self.assertLess(time.time() - t0, 10)

    def test_time_limit_and_extend(self):
        self.c = cfg(self.tmp, session_minutes=0.03)  # 1.8 s
        w = irun.Worker(irun.LocalTransport(self.br), self.c, log=self.logs.append)
        th = threading.Thread(target=lambda: setattr(self, "reason", w.run()), daemon=True)
        t0 = time.time()
        th.start()
        self.wait_ready()
        self.put("ctl/extend-1", "0.05")  # +3 s
        th.join(20)
        self.assertEqual(self.reason, "time limit")
        self.assertGreater(time.time() - t0, 3.5)

    def test_hard_limit_caps_extend(self):
        self.c = cfg(self.tmp, session_minutes=0.02, hard_minutes=0.04)  # 1.2 s / 2.4 s
        w = irun.Worker(irun.LocalTransport(self.br), self.c, log=self.logs.append)
        th = threading.Thread(target=lambda: setattr(self, "reason", w.run()), daemon=True)
        t0 = time.time()
        th.start()
        self.wait_ready()
        self.put("ctl/extend-a", "60")
        th.join(20)
        self.assertLess(time.time() - t0, 5)


class TestNamesAndFiles(Base):
    def test_bad_and_duplicate_names_rejected(self):
        self.put("cmd/001.sh", "echo one\n")
        self.put("cmd/001.py", "print('dup')\n")
        self.put("cmd/bad name.sh", "echo x\n")
        self.start()
        self.wait_for("out/001.json")
        self.wait_for("out/001.dup.json")
        self.assertIn("duplicate", self.out("001.dup")["error"])
        self.wait_for("out/bad_name.sh.rejected.json")
        self.stop()
        self.assertEqual(self.status()["commands"]["done"], 1)

    def test_files_exported_with_caps(self):
        self.start(file_max_kb=1)
        self.put("cmd/001.sh", 'echo small > "$IR_FILES/a.txt"; mkdir -p "$IR_FILES/sub"; echo x > "$IR_FILES/sub/b.txt";'
                               ' head -c 4096 /dev/zero > "$IR_FILES/big.bin"\n')
        self.wait_for("out/001.json")
        files = {f["path"]: f for f in self.out("001")["files"]}
        self.assertNotIn("skipped", files["a.txt"])
        self.assertEqual(files["big.bin"]["skipped"], "too large")
        self.assertTrue(os.path.exists(os.path.join(self.br, "files", "001", "sub", "b.txt")))
        self.assertFalse(os.path.exists(os.path.join(self.br, "files", "001", "big.bin")))
        self.stop()

    def test_exec_hook_replaces_default(self):
        hook = os.path.join(self.tmp, "hook.sh")
        with open(hook, "w") as f:
            f.write('echo "hook got $(basename "$1") name=$IR_CMD_NAME"; bash "$1"\n')
        self.start(exec_hook=hook)
        self.put("cmd/001-x.sh", "echo inner\n")
        self.wait_for("out/001-x.json")
        t = self.txt("001-x")
        self.assertIn("hook got 001-x.sh name=001-x", t)
        self.assertIn("inner", t)
        self.stop()

    def test_hook_can_call_default_behaviour(self):
        hook = os.path.join(self.tmp, "hook2.sh")
        irun_py = os.path.abspath(irun.__file__)
        with open(hook, "w") as f:
            f.write(f'echo "[wrap] $IR_CMD_NAME"; exec python3 {irun_py} --exec-default "$1"\n')
        self.start(exec_hook=hook)
        self.put("cmd/001.sh", 'echo "export W=via-env" >> "$IR_ENV"\n')
        self.wait_for("out/001.json")
        self.put("cmd/002.sh", "echo w=$W; pwd\n")
        self.wait_for("out/002.json")
        t = self.txt("002")
        self.assertIn("[wrap] 002", t)
        self.assertIn("w=via-env", t)  # default behaviour (env file sourcing) kept
        self.assertIn(self.c["workdir"], t)
        self.stop()

    def test_missing_interpreter_reports_127(self):
        self.start()
        self.put("cmd/001", "no shebang here\n")
        self.wait_for("out/001.json")
        self.assertNotEqual(self.out("001")["exit"], 0)
        self.stop()


class TestReviewFeatures(Base):
    """Coach review 2026-12-04: checksums, PDK/foundry deny-list, peak memory, session resources."""

    def test_exported_files_have_sha256(self):
        self.start()
        self.put("cmd/001.sh", 'printf abc > "$IR_FILES/a.txt"\n')
        self.wait_for("out/001.json")
        f = self.out("001")["files"][0]
        self.assertEqual(f["sha256"], "ba7816bf8f01cfea414140de5dae2223b00361a396177a9cb410ff61f20015ad")
        self.assertEqual(f["bytes"], 3)
        self.stop()

    def test_pdk_and_layout_files_are_never_committed(self):
        self.start()
        self.put("cmd/001.sh", 'cd "$IR_FILES"; echo x > cells.LIB; echo x > tech.lef; echo x > top.gds; '
                               'echo x > rules.lydrc; echo ok > metrics.csv\n')
        self.wait_for("out/001.json")
        files = {f["path"]: f for f in self.out("001")["files"]}
        for n in ("cells.LIB", "tech.lef", "top.gds", "rules.lydrc"):
            self.assertIn("denied", files[n]["skipped"], n)
            self.assertIn("sha256", files[n], n)  # checksum still reported
            self.assertFalse(os.path.exists(os.path.join(self.br, "files", "001", n)), n)
        self.assertNotIn("skipped", files["metrics.csv"])
        self.assertTrue(os.path.exists(os.path.join(self.br, "files", "001", "metrics.csv")))
        self.stop()

    def test_copies_of_private_source_files_are_never_committed(self):
        kit = hashlib.sha256(b"cell model\n").hexdigest()
        self.start(private_hashes=frozenset({kit}))
        self.put("cmd/001.sh", 'cd "$IR_FILES"; echo "cell model" > renamed.v; echo "my design" > top.v\n')
        self.wait_for("out/001.json")
        files = {f["path"]: f for f in self.out("001")["files"]}
        self.assertIn("private-source", files["renamed.v"]["skipped"])
        self.assertEqual(files["renamed.v"]["sha256"], kit)
        self.assertFalse(os.path.exists(os.path.join(self.br, "files", "001", "renamed.v")))
        self.assertNotIn("skipped", files["top.v"])
        self.stop()

    def test_load_hashes(self):
        p = os.path.join(self.tmp, "kit.sha256")
        with open(p, "w") as f:
            f.write("ABC123  ./a.lib\n\ndef456\n")
        self.assertEqual(irun.load_hashes(p), frozenset({"abc123", "def456"}))
        self.assertEqual(irun.load_hashes(os.path.join(self.tmp, "missing")), frozenset())
        self.assertEqual(irun.load_hashes(None), frozenset())
        self.assertTrue(irun.denied("model.SP", irun.DEFAULT_DENY))

    def test_deny_list_can_be_changed(self):
        self.start(files_deny="*.csv")
        self.put("cmd/001.sh", 'cd "$IR_FILES"; echo x > top.gds; echo x > m.csv\n')
        self.wait_for("out/001.json")
        files = {f["path"]: f for f in self.out("001")["files"]}
        self.assertNotIn("skipped", files["top.gds"])
        self.assertIn("denied", files["m.csv"]["skipped"])
        self.stop()

    def test_peak_rss_reported(self):
        self.start()
        self.put("cmd/001.py", "b = bytearray(120 * 1024 * 1024)\nfor i in range(0, len(b), 4096): b[i] = 1\nprint('ok')\n")
        self.wait_for("out/001.json")
        r = self.out("001")
        self.assertEqual(r["exit"], 0)
        self.assertGreaterEqual(r["peak_rss_mb"], 100)
        self.stop()

    def test_peak_rss_reported_after_cancel(self):
        self.start()
        self.put("cmd/001.sh", "echo go; sleep 30\n")
        self.wait_for("out/001.txt")
        time.sleep(0.5)
        self.put("ctl/cancel-001", "")
        self.wait_for("out/001.json")
        r = self.out("001")
        self.assertTrue(r["cancelled"])
        self.assertIsNotNone(r["exit"])
        self.assertIsNotNone(r["peak_rss_mb"])
        self.stop()

    def test_status_has_session_resources(self):
        self.start()
        res = self.status()["resources"]
        self.assertGreater(res["mem_used_peak_gb"], 0)
        self.assertGreater(res["disk_free_min_gb"], 0)
        self.stop()


class TestKillTree(unittest.TestCase):
    def test_already_gone_group_still_gets_a_return_code(self):
        import subprocess
        p = subprocess.Popen(["true"], start_new_session=True)
        os.waitpid(p.pid, 0)  # reaped behind Popen's back: group gone, returncode unknown
        irun.kill_tree(p, irun.reaper(p))
        self.assertIsNotNone(p.returncode)


class TestGracefulStop(Base):
    def test_cancel_gives_the_command_time_to_clean_up(self):
        self.start()
        marker = os.path.join(self.tmp, "cleaned-up")
        self.put("cmd/001.sh", f"trap 'sleep 1; echo bye > {marker}; exit 0' TERM; echo go; sleep 30 & wait\n")
        self.wait_for("out/001.txt")
        time.sleep(0.5)
        self.put("ctl/cancel-001", "")
        self.wait_for("out/001.json")
        self.assertTrue(os.path.exists(marker), "TERM handler was cut short (no grace period before KILL)")
        self.stop()


class TestGuiRouting(Base):
    def test_gui_files_bypass_hook_and_container(self):
        w = irun.Worker(irun.LocalTransport(self.br), cfg(self.tmp, container="c1", exec_hook="/x/hook.sh"))
        self.assertEqual(w.command_argv("/s/005-view.gui"), ["bash", irun.GUI_SH, "--file", "/s/005-view.gui"])
        self.assertTrue(os.path.exists(irun.GUI_SH))

    def test_gui_command_without_screen_fails_clearly(self):
        os.environ.pop("DISPLAY", None)
        self.start()
        self.put("cmd/001.gui", "key alt+Tab\n")
        self.wait_for("out/001.json")
        self.assertNotEqual(self.out("001")["exit"], 0)
        self.assertIn("no virtual screen", self.txt("001"))
        self.stop()

    def test_status_reports_gui_and_private_source(self):
        self.start(gui={"display": ":99", "size": "1600x1000x24"},
                   private_source={"repo": "o/kit", "commit": "abc", "dir": "/t/kit"})
        st = self.status()
        self.assertEqual(st["gui"]["display"], ":99")
        self.assertEqual(st["private_source"]["repo"], "o/kit")
        self.stop()

    def test_private_token_hidden(self):
        self.assertIn("PRIVATE_TOKEN", irun.HIDDEN)


class TestResume(Base):
    def test_resume_skips_done_and_old_stop(self):
        os.makedirs(os.path.join(self.br, "out"))
        self.put("cmd/001.sh", "echo should-not-run\n")
        self.put("out/001.json", '{"exit": 0}')
        self.put("ctl/STOP", "")
        self.put("ctl/extend-old", "300")
        self.put("status.json", json.dumps({"state": "ended", "updated": irun.iso(time.time())}))
        self.start(session_minutes=0.05)
        self.put("cmd/002.sh", "echo runs\n")
        self.wait_for("out/002.json")
        self.assertEqual(self.out("001"), {"exit": 0})
        self.th.join(20)
        self.assertEqual(self.reason, "time limit")  # old STOP removed, old extend not re-applied

    def test_busy_session_refused(self):
        self.put("status.json", json.dumps({"state": "ready", "updated": irun.iso(time.time() - 30)}))
        w = irun.Worker(irun.LocalTransport(self.br), cfg(self.tmp), log=self.logs.append)
        with self.assertRaises(SystemExit) as e:
            w.run()
        self.assertIn("still served", str(e.exception))

    def test_stale_session_taken_over(self):
        self.put("status.json", json.dumps({"state": "running", "updated": irun.iso(time.time() - 3600)}))
        self.start()
        self.stop()
        self.assertEqual(self.reason, "STOP")


FAKE_CLI = r'''#!/usr/bin/env python3
# Fake container CLI: `exec [-i] [-w dir] [-e K]... NAME cmd...` runs cmd on this machine in a NEW session,
# like a real container runtime: killing this client does NOT stop the command (the bug the wrapper fixes).
import os, subprocess, sys
a = sys.argv[1:]
assert a[0] == "exec", a
a, cwd = a[1:], None
while a and a[0].startswith("-"):
    if a[0] == "-i": a = a[1:]
    elif a[0] == "-w": cwd, a = a[1], a[2:]
    elif a[0] == "-e": a = a[2:]
    else: raise SystemExit("unknown flag " + a[0])
p = subprocess.Popen(a[1:], cwd=cwd, start_new_session=True)
sys.exit(p.wait())
'''


class TestContainerMode(Base):
    def start_ctr(self, **kw):
        cli = os.path.join(self.tmp, "fakectr")
        with open(cli, "w") as f:
            f.write(FAKE_CLI)
        os.chmod(cli, 0o755)
        self.start(container="ctr1", container_cli=cli, **kw)

    def test_exit_code_and_env_through_wrapper(self):
        self.start_ctr()
        self.put("cmd/001.sh", 'echo "export Z=zz" >> "$IR_ENV"\n')
        self.wait_for("out/001.json")
        self.put("cmd/002.sh", "echo z=$Z; exit 5\n")
        self.wait_for("out/002.json")
        self.assertEqual(self.out("002")["exit"], 5)
        self.assertIn("z=zz", self.txt("002"))
        self.stop()

    def test_cancel_stops_the_process_inside_the_container(self):
        self.start_ctr(live_s=0.3)
        marker = os.path.join(self.tmp, "still-running")
        self.put("cmd/001.sh", f"echo started; sleep 3; touch {marker}\n")
        end = time.time() + 10
        while time.time() < end and "started" not in (open(os.path.join(self.br, "out", "001.txt")).read()
                                                      if os.path.exists(os.path.join(self.br, "out", "001.txt")) else ""):
            time.sleep(0.1)
        self.put("ctl/cancel-001", "")
        self.wait_for("out/001.json")
        self.assertTrue(self.out("001")["cancelled"])
        time.sleep(4)
        self.assertFalse(os.path.exists(marker), "command kept running inside the container after cancel")
        self.stop()

    def test_timeout_stops_the_process_inside_the_container(self):
        self.start_ctr(cmd_timeout=1)
        marker = os.path.join(self.tmp, "still-running2")
        self.put("cmd/001.sh", f"(sleep 3; touch {marker}) & sleep 3\n")
        self.wait_for("out/001.json")
        self.assertTrue(self.out("001")["timed_out"])
        time.sleep(4)
        self.assertFalse(os.path.exists(marker), "child kept running inside the container after timeout")
        self.stop()


class TestArgv(unittest.TestCase):
    def test_container_argv(self):
        a = irun.default_argv("/s/001.py", "/s/env.sh", {"container": "irun-x", "workdir": "/w"})
        self.assertEqual(a[:5], ["docker", "exec", "-i", "-w", "/w"])
        self.assertEqual(a[-12:], ["irun-x", "sh", "-c", irun.WRAP, "irun-wrap",
                                   "sh", "-c", '. "$1"; shift; exec "$@"', "irun", "/s/env.sh", "python3", "/s/001.py"])
        self.assertIn("IR_FILES", a)

    def test_container_passes_ir_vars_but_not_secrets(self):
        a = irun.default_argv("/s/1.sh", "/s/env.sh", {"container": "c", "workdir": "/w"},
                              {"IR_PDK": "x", "IR_GIT_URL": "secret", "OTHER": "y"})
        self.assertIn("IR_PDK", a)
        self.assertNotIn("IR_GIT_URL", a)
        self.assertNotIn("OTHER", a)

    def test_host_sh_sources_env(self):
        a = irun.default_argv("/s/001.sh", "/s/env.sh", {"workdir": "/w"})
        self.assertEqual(a, ["bash", "-c", '. "$1"; . "$2"', "irun", "/s/env.sh", "/s/001.sh"])


if __name__ == "__main__":
    unittest.main()
