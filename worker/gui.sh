#!/usr/bin/env bash
# irun-gui: drive the session's virtual screen (Xvfb, started with `gui: true`) - screenshots, keys, mouse, windows.
#
#   irun-gui <action> [args]          one action (from a .sh command or the SSH shell)
#   cmd/<name>.gui                    command file: one action per line, '#' = comment. Runs on the RUNNER (also in
#                                     container mode) and ends with a screenshot -> files/<name>/screen.png
#                                     (line "noshot" = no final screenshot). Stops at the first failing action.
# Actions:
#   shot [file.png] [scale%]   screenshot (default $IR_FILES/screen.png)      run <command...>  start a program
#   key <keys...>              e.g. key alt+Tab | key ctrl+s | key Return     type <text>       type text
#   click X Y [button] [n]     move + click (1 left, 2 middle, 3 right)       dclick X Y / rclick X Y
#   move X Y | drag X1 Y1 X2 Y2 | scroll up|down [n] | mouse (print position)
#   windows (list) | focus <title|class> | active (print active window title) | waitfor <title|class> | wait <s>
set -uo pipefail
set -f   # no glob expansion of action arguments
: "${DISPLAY:?no virtual screen - start the session with gui: true}"

shot() {
  local f="${1:-${IR_FILES:-.}/screen.png}" s="${2:-}"
  case "$f" in /*) ;; *) f="${IR_FILES:-.}/$f";; esac
  mkdir -p "$(dirname "$f")"
  if command -v import >/dev/null 2>&1; then
    import -silent -window root ${s:+-resize "$s"} "png:$f"
  elif command -v magick >/dev/null 2>&1; then
    magick import -silent -window root ${s:+-resize "$s"} "png:$f"
  else
    ffmpeg -loglevel error -y -f x11grab -i "$DISPLAY" -frames:v 1 \
      ${s:+-vf "scale=iw*${s%\%}/100:-1"} "$f"
  fi || { echo "screenshot failed"; return 1; }
  # caption: lets a reader who cannot see the image follow the run
  echo "screenshot: $f ($(stat -c %s "$f") bytes, $(xdotool getdisplaygeometry | tr ' ' x) screen," \
       "active window: $(xdotool getactivewindow getwindowname 2>/dev/null || echo none))"
}

findwin() {  # first visible window whose title, else class, contains $1 (programs often retitle their windows)
  { xdotool search --onlyvisible --name "$1" || xdotool search --onlyvisible --class "$1"; } 2>/dev/null | head -1
}

act() {
  local a="$1"; shift
  case "$a" in
    shot|screenshot) shot "${1:-}" "${2:-}" ;;
    key) xdotool key --clearmodifiers "$@" ;;
    type) xdotool type --delay 40 -- "$*" ;;
    click) xdotool mousemove --sync "$1" "$2" click --repeat "${4:-1}" "${3:-1}" ;;
    dclick) xdotool mousemove --sync "$1" "$2" click --repeat 2 1 ;;
    rclick) xdotool mousemove --sync "$1" "$2" click 3 ;;
    move) xdotool mousemove --sync "$1" "$2" ;;
    drag) xdotool mousemove --sync "$1" "$2" mousedown 1 mousemove --sync "$3" "$4" mouseup 1 ;;
    scroll) local b=5; [ "${1:-down}" = up ] && b=4; xdotool click --repeat "${2:-3}" "$b" ;;
    mouse) xdotool getmouselocation ;;
    windows) wmctrl -lG 2>/dev/null || xdotool search --onlyvisible --name . getwindowname %@ ;;
    focus)
      local w; w=$(findwin "$*")
      [ -n "$w" ] || { echo "no window matching: $* (title or class; see: windows)"; return 1; }
      xdotool windowactivate --sync "$w" ;;
    active) xdotool getactivewindow getwindowname ;;
    waitfor)
      local i=0
      until [ -n "$(findwin "$*")" ]; do
        sleep 1; i=$((i + 1)); [ $i -ge "${IR_GUI_WAIT_S:-60}" ] && { echo "timeout waiting for window: $*"; return 1; }
      done ;;
    wait) sleep "${1:-1}" ;;
    run) setsid -f bash -c "$*" >>"${IR_STATE:-/tmp}/gui-run.log" 2>&1 </dev/null ;;
    noshot) : ;;
    *) echo "unknown action: $a (see worker/gui.sh)"; return 2 ;;
  esac
}

if [ "${1:-}" = "--file" ]; then
  file="$2" rc=0 autoshot=1
  grep -qx '[[:space:]]*noshot[[:space:]]*' "$file" && autoshot=0
  while IFS= read -r line || [ -n "$line" ]; do
    line="${line%$'\r'}"
    [ -z "${line//[[:space:]]/}" ] && continue
    case "$line" in \#* | [[:space:]]\#*) continue ;; esac
    echo "> $line"
    read -r a rest <<<"$line"
    case "$a" in
      run|type|focus|waitfor) act "$a" "$rest" ;;   # the rest of the line verbatim (spaces, quotes)
      *) act "$a" $rest ;;                          # shellcheck disable=SC2086
    esac || { rc=$?; echo "action failed (exit $rc): $line"; break; }
    sleep "${IR_GUI_STEP_DELAY:-0.3}"
  done <"$file"
  [ "$autoshot" = 1 ] && { shot "${IR_FILES:-.}/screen.png" "${IR_GUI_SHOT_SCALE:-}" || rc=${rc:-1}; }
  exit "$rc"
fi
[ $# -ge 1 ] || { sed -n '2,15p' "$0"; exit 2; }
act "$@"
