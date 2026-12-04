# GUI sessions: screenshots, keyboard, mouse

Start a session with `gui: true` and the runner gets a **virtual screen** (Xvfb, default 1600×1000, with the
openbox window manager). Any program that opens a window (KLayout, Magic, xschem, OpenROAD GUI, a browser…) draws
on it. A person, an LLM or an agent then **looks** at it through screenshots and **operates** it with keys and
mouse — the same way as normal commands: commit a file, read the result.

```
agent / person                                  runner (gui: true)
commit cmd/005-look.gui  ─────────────►  gui.sh: run / key alt+Tab / click 400 300 / type … / shot
read out/005-look.txt          ◄───────  action log (+ window titles, mouse position)
read files/005-look/screen.png ◄───────  screenshot taken at the end (sha256 in out/005-look.json)
```

## 1. Start

| where | how |
|---|---|
| this repo | Actions → "Start a session" → tick **gui** |
| your repo | `templates/interactive.yml` has a `gui` input; or `with: gui: true` (and `gui_size: 1920x1080x24`) |
| agent (MCP) | `actions_run_trigger` `run_workflow` … inputs `{"session": "view-1", "gui": "true"}` |

`status.json` → `"gui": {"display": ":99", "size": "1600x1000x24"}` once it is up.

## 2. `.gui` command files

`cmd/<name>.gui` = one action per line (`#` = comment). Actions run in order and stop at the first failure.
At the end a screenshot is saved as `files/<name>/screen.png` (add a line `noshot` to skip it).

```
# cmd/005-look.gui
run xterm
waitfor xterm
key alt+Tab
click 400 300
type make all
key Return
wait 5
```

| action | what it does |
|---|---|
| `shot [file.png] [scale%]` | screenshot (default `screen.png`; `shot small.png 50%` = half size) |
| `run <command…>` | start a program in the background (its output → `$IR_STATE/gui-run.log`) |
| `waitfor <title or class>` | wait until a visible window whose title (else class, e.g. `xterm`, `klayout`) contains the text (max `IR_GUI_WAIT_S`, 60 s) |
| `key <keys…>` | key presses: `alt+Tab`, `ctrl+s`, `Return`, `Escape`, `ctrl+alt+t`, `F5`, `super` … (xdotool names) |
| `type <text>` | type text into the focused window |
| `click X Y [button] [count]` | move and click (1 left, 2 middle, 3 right) |
| `dclick X Y` / `rclick X Y` | double click / right click |
| `move X Y` · `drag X1 Y1 X2 Y2` · `scroll up\|down [n]` | mouse move, drag with the left button, wheel |
| `mouse` | print the mouse position (`x:… y:…`) |
| `windows` | list windows with position and size (`wmctrl -lG`) |
| `focus <title or class>` | bring a window to the front (same matching as `waitfor`) |
| `active` | print the title of the active window |
| `wait <seconds>` | pause |
| `noshot` | no screenshot at the end |

`run`, `type`, `focus` and `waitfor` take the **rest of the line as-is** (spaces and quotes kept), e.g.
`run xterm -xrm 'XTerm*allowTitleOps: false' -T work`.

**Window titles change.** Many programs retitle their window (a shell in xterm sets it to `user@host: dir`), so
match by class (`focus xterm`) or keep the title (`xterm -xrm 'XTerm*allowTitleOps: false' -T name`). `windows`
shows the current titles.

Coordinates are screen pixels from the top-left corner. Read them off a full-size screenshot (if you take a
scaled one, scale the numbers back).

**`.gui` files always run on the runner**, also in container mode (the screen lives there; programs inside the
container still draw on it, see §4). They are not passed through a profile's exec hook.

## 3. From scripts and SSH: `irun-gui`

The same actions are on the `PATH` as `irun-gui`, so a normal `.sh` command (or an SSH shell) can mix work and GUI:

```sh
# cmd/006-gds.sh
klayout -e results/top.gds &          # open a viewer
sleep 8
irun-gui key ctrl+shift+f             # fit all
irun-gui shot gds.png                 # → files/006-gds/gds.png
```

Relative screenshot paths go to `$IR_FILES`, so they come back as `files/<name>/…`.

## 4. Container mode

With `image:` + `gui: true` the X socket (`/tmp/.X11-unix`) and `DISPLAY` are passed into the container, so a GUI
program started by a container command shows up on the same screen. Drive it with a `.gui` file (runs on the runner).

## 5. Viewing screenshots

| who | how |
|---|---|
| person | open `files/<name>/screen.png` on GitHub (branch `irun/<session>`) |
| agent with file tools | read `files/<name>/screen.png` (binary): e.g. custom MCP `read_file_any_size` (base64); check `sha256` from `out/<name>.json` |
| agent that can see images | custom GitHub MCP `read_file_any_size` with `as: "image"` (runner 0.41.0+): the PNG comes back as an MCP image item (whole file, ≤ 1 MiB) — then decide the next `click` / `key`. Whether the picture is shown depends on the client: Claude Desktop / Cursor / VS Code render image items; Copilot Studio agents (verified 2026-12-04) receive it but do not render it — use the caption line and `windows` / `active` there. |

Every screenshot also prints a **caption line** to `out/<name>.txt`, e.g.
`screenshot: …/screen.png (11882 bytes, 1600x1000 screen, active window: term-one)`, so a reader that cannot see
images can still follow the run (together with `windows` / `active`).

A typical agent loop: `.gui` file → read `screen.png` → pick coordinates → next `.gui` file. Each round trip is
~10–20 s, so batch several actions per file when you don't need to look in between.

## 6. Limits

- No live remote desktop (VNC/noVNC) yet: the screen is seen through screenshots only. A live desktop would need a
  password-protected tunnel and is only sensible for private repos — open item in DESIGN.md.
- Screenshots are committed to the session branch: on a **public** repo they are public. Don't open licensed-kit
  layouts (SCL etc.) on screen in a public repo — use a private repo (LIMITS.md).
- PNG size: 11–36 KB measured for a few terminals at 1600×1000; detailed layouts are larger. Use `shot x.png 50%`
  for quick looks.
- Window manager: openbox (`--sm-disable`; without it openbox exits on GitHub runners — found live). If openbox does
  not come up the runner falls back to fluxbox and warns. Without a window manager `focus` / `active` / Alt+Tab fail
  with "_NET_ACTIVE_WINDOW not supported". Programs that need a full desktop (GNOME/KDE services) may complain but
  usually run.

## 7. Verified

Self-test run 47373841009 (2026-12-04, main `c40f5e9d`), host and container session with `gui: true`:
two xterms → `active` = term-two → `key alt+Tab` → `active` = term-one; `click 200 150` → `mouse` = `x:200 y:150`;
`type echo typed-ok > /tmp/irun-typed.txt` + `key Return` reached the shell (file written); screenshots are PNG
(11,882 B full, 35,726 B half-size) with matching sha256; `irun-gui` works from a `.sh` command; in container
mode the container sees `DISPLAY=:99` + the X socket and `.gui` files run on the runner. Setup cost: ~13 s
(apt install + Xvfb + openbox).
