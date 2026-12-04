#!/usr/bin/env bash
# Host-side glue for the interactive runner (GitHub Actions).
#   ir.sh profile <name>     run profiles/<name>/setup.sh (if any), export IR_EXEC_HOOK from profiles/<name>/exec.sh
#   ir.sh private            clone a PRIVATE source (e.g. a licensed PDK kit) read-only, only in private repos
#   ir.sh gui                start a virtual screen (Xvfb + openbox), tools for screenshots / keys / mouse
#   ir.sh container          start the session's long-lived container (IR_IMAGE), export IR_CONTAINER
#   ir.sh ssh                optional tmate SSH, only for the GitHub SSH keys of the person who started the run
#   ir.sh stop-container     remove the container (end of job)
# Settings come from the environment (see .github/workflows/session.yml). Exports go to $GITHUB_ENV.
set -euo pipefail
IR_HOME="${IR_HOME:?IR_HOME (checkout of interactive-runner) not set}"
genv() { echo "$1=$2" >> "${GITHUB_ENV:-/dev/null}"; export "$1=$2"; }

do_profile() {
  local name="$1" dir="$IR_HOME/profiles/$1"
  case "$name" in *[!A-Za-z0-9._-]*|"") echo "::error::bad profile name: $name"; exit 1;; esac
  if [ ! -d "$dir" ]; then
    echo "::error::unknown profile '$name' (have: $(ls "$IR_HOME/profiles" | tr '\n' ' '))"; exit 1
  fi
  genv IR_PROFILE_DIR "$dir"
  if [ -f "$dir/setup.sh" ]; then echo "profile $name: setup"; bash "$dir/setup.sh"; fi
  if [ -f "$dir/exec.sh" ] && [ -z "${IR_EXEC_HOOK:-}" ]; then genv IR_EXEC_HOOK "$dir/exec.sh"; fi
  echo "profile $name loaded"
}

repo_is_private() {  # prints true / false / unknown for the repo running the workflow
  gh api "repos/${GITHUB_REPOSITORY:?}" --jq .private 2>/dev/null || echo unknown
}

do_private() {
  local repo="${IR_PRIVATE_REPO:?IR_PRIVATE_REPO not set}" ref="${IR_PRIVATE_REF:-}"
  local dest="${IR_PRIVATE_BASE:-${RUNNER_TEMP:-/tmp}/irun-private}"
  case "$repo" in [A-Za-z0-9]*/[A-Za-z0-9._-]*) ;; *) echo "::error::private_repo must be owner/name"; exit 1;; esac
  case "$repo$ref" in *[!A-Za-z0-9._/-]*) echo "::error::bad characters in private_repo / private_ref"; exit 1;; esac
  [ -n "${PRIVATE_TOKEN:-}" ] || {
    echo "::error::private_repo needs the secret private_token (a fine-grained PAT with Contents: Read-only on $repo)"; exit 1; }
  local vis; vis=$(repo_is_private)
  if [ "$vis" != true ]; then
    echo "::error::refused: $GITHUB_REPOSITORY is not a private repo (private=$vis). A private source (e.g. a licensed" \
         "PDK kit) may only be used by sessions of a PRIVATE repo, because session outputs are committed to its branch."
    exit 1
  fi
  rm -rf "$dest"; mkdir -p "$dest"
  local auth; auth=$(printf 'x-access-token:%s' "$PRIVATE_TOKEN" | base64 -w0)
  echo "::add-mask::$auth"
  # the token is passed for this clone only (-c), never written to .git/config
  if ! git -c "http.https://github.com/.extraheader=AUTHORIZATION: basic $auth" clone --quiet --depth 1 \
      ${ref:+--branch "$ref"} "https://github.com/$repo.git" "$dest/src"; then
    echo "::error::could not clone $repo${ref:+ @ $ref} - check the token (Contents: Read-only on that repo) and the ref"
    exit 1
  fi
  local sha; sha=$(git -C "$dest/src" rev-parse HEAD)
  # sha256 of every kit file: the runner refuses to export identical copies under any name (e.g. .v models)
  (cd "$dest/src" && find . -path ./.git -prune -o -type f -print0 | xargs -0 -r sha256sum) \
    | cut -d" " -f1 | sort -u > "$dest/kit.sha256"
  genv IR_PRIVATE_HASHES "$dest/kit.sha256"
  chmod -R a-w "$dest/src"
  genv IR_PRIVATE_DIR "$dest/src"
  genv IR_PRIVATE_COMMIT "$sha"
  echo "private source $repo @ ${sha:0:12} -> $dest/src (read-only, $(du -sh "$dest/src" | cut -f1)," \
       "$(wc -l < "$dest/kit.sha256") distinct files hashed)"
}

do_gui() {
  local size="${IR_GUI_SIZE:-1600x1000x24}" d=":${IR_GUI_DISPLAY_NUM:-99}" st="${IR_STATE:-/tmp}"
  case "$size" in [0-9]*x[0-9]*x[0-9]*) ;; *) echo "::error::gui_size must look like 1600x1000x24"; exit 1;; esac
  echo "installing the virtual screen tools"
  sudo apt-get update -qq >/dev/null 2>&1 || true
  sudo DEBIAN_FRONTEND=noninteractive apt-get install -y -qq --no-install-recommends \
    xvfb xdotool wmctrl openbox imagemagick x11-apps x11-utils xterm >/dev/null
  mkdir -p "$st"
  setsid -f Xvfb "$d" -screen 0 "$size" -nolisten tcp -ac >"$st/xvfb.log" 2>&1 </dev/null
  local i
  for i in $(seq 1 50); do DISPLAY=$d xdotool getdisplaygeometry >/dev/null 2>&1 && break; sleep 0.2; done
  if ! DISPLAY=$d xdotool getdisplaygeometry >/dev/null 2>&1; then
    echo "::error::virtual screen did not start"; cat "$st/xvfb.log"; exit 1
  fi
  # window manager: focus, Alt+Tab, decorations. openbox first; fluxbox if openbox does not come up
  start_wm() {  # $1 = command line; true once an EWMH window manager answers
    echo "--- $1" >>"$st/wm.log"
    # shellcheck disable=SC2086
    DISPLAY=$d setsid -f $1 >>"$st/wm.log" 2>&1 </dev/null
    for i in $(seq 1 25); do DISPLAY=$d wmctrl -m >/dev/null 2>&1 && return 0; sleep 0.2; done
    return 1
  }
  if ! start_wm "openbox --sm-disable"; then
    echo "openbox did not come up, trying fluxbox"
    sudo DEBIAN_FRONTEND=noninteractive apt-get install -y -qq --no-install-recommends fluxbox >/dev/null 2>&1 || true
    start_wm fluxbox || echo "::warning::no window manager came up - focus / Alt+Tab will not work (see the log below)"
  fi
  sed 's/^/  wm: /' "$st/wm.log" | tail -n 20
  DISPLAY=$d xsetroot -solid '#2b3a4a' 2>/dev/null || true
  genv DISPLAY "$d"
  genv IR_GUI on
  genv IR_GUI_SIZE "$size"
  chmod +x "$IR_HOME/worker/bin/"* 2>/dev/null || true   # files committed via the API carry no exec bit
  echo "$IR_HOME/worker/bin" >> "${GITHUB_PATH:-/dev/null}"
  echo "virtual screen $d $(DISPLAY=$d xdotool getdisplaygeometry | tr ' ' x), window manager: $(DISPLAY=$d wmctrl -m | head -1)"
}

do_container() {
  [ -n "${IR_IMAGE:-}" ] || { echo "no image: commands run on the runner itself"; return 0; }
  local name="irun-${IR_SESSION:-x}"
  local cli="${IR_CONTAINER_CLI:-docker}"
  local ws="${GITHUB_WORKSPACE:-$PWD}" st="${IR_STATE:?IR_STATE not set}"
  local args=()
  if [ -n "${IR_CONTAINER_USER:-}" ]; then args+=(--user "$IR_CONTAINER_USER"); fi
  # virtual screen: the X socket + DISPLAY, so GUI programs inside the container draw on it
  if [ -n "${DISPLAY:-}" ] && [ -d /tmp/.X11-unix ]; then args+=(-v /tmp/.X11-unix:/tmp/.X11-unix -e "DISPLAY=$DISPLAY"); fi
  # private source: read-only, same path
  if [ -n "${IR_PRIVATE_DIR:-}" ]; then args+=(-v "$IR_PRIVATE_DIR:$IR_PRIVATE_DIR:ro"); fi
  echo "pulling $IR_IMAGE"
  "$cli" pull -q "$IR_IMAGE"
  # same paths inside and out: the workspace + the session state dir ($IR_FILES, $IR_ENV, command copies).
  # NOT all of RUNNER_TEMP: the worker's branch checkout (with the job token in its git config) stays outside.
  mkdir -p "$st"
  # shellcheck disable=SC2086
  "$cli" run -d --name "$name" "${args[@]}" -v "$ws:$ws" -v "$st:$st" -w "$ws" \
    ${IR_CONTAINER_OPTIONS:-} --entrypoint "" "$IR_IMAGE" sleep infinity >/dev/null
  "$cli" exec "$name" sh -c 'command -v bash >/dev/null' || echo "::warning::image has no bash: use .py or shebang commands"
  genv IR_CONTAINER "$name"
  echo "container $name up ($IR_IMAGE)"
}

do_stop_container() {
  [ -n "${IR_CONTAINER:-}" ] || return 0
  "${IR_CONTAINER_CLI:-docker}" rm -f "$IR_CONTAINER" >/dev/null 2>&1 || true
}

do_ssh() {
  mkdir -p "$HOME/bin" "$HOME/.ssh"
  if [ -n "${IR_CONTAINER:-}" ]; then
    printf '#!/bin/sh\nexec %s exec -it -w %s %s bash -l\n' "${IR_CONTAINER_CLI:-docker}" "${IR_WORKDIR:-$PWD}" "$IR_CONTAINER" > "$HOME/bin/irun-shell"
  else
    printf '#!/bin/sh\ncd %s && exec bash -l\n' "${IR_WORKDIR:-$PWD}" > "$HOME/bin/irun-shell"
  fi
  chmod +x "$HOME/bin/irun-shell"
  local keys="$HOME/.ssh/tmate_keys"
  curl -fsSL "https://github.com/${GITHUB_ACTOR}.keys" > "$keys" || true
  if [ ! -s "$keys" ]; then
    echo "::warning::SSH skipped: GitHub user ${GITHUB_ACTOR} has no public SSH key (github.com/settings/keys)"
    return 0
  fi
  if ! command -v tmate >/dev/null; then
    sudo apt-get install -y -qq tmate >/dev/null 2>&1 || { echo "::warning::tmate install failed, SSH skipped"; return 0; }
  fi
  tmate -a "$keys" -S /tmp/tmate.sock new-session -d -c "${IR_WORKDIR:-$HOME}" "PATH=$HOME/bin:$IR_HOME/worker/bin:\$PATH bash -l"
  tmate -S /tmp/tmate.sock wait tmate-ready
  local ssh; ssh=$(tmate -S /tmp/tmate.sock display -p '#{tmate_ssh}')
  echo "$ssh" > "${RUNNER_TEMP:-/tmp}/irun-ssh.txt"
  genv IR_SSH_FILE "${RUNNER_TEMP:-/tmp}/irun-ssh.txt"
  {
    echo "### SSH (only ${GITHUB_ACTOR}'s GitHub SSH keys work)"
    echo '```'; echo "$ssh"; echo '```'
    echo "Type \`irun-shell\` to get the same shell the commands use; \`irun-gui shot\` etc. for the virtual screen."
  } >> "${GITHUB_STEP_SUMMARY:-/dev/null}"
  echo "SSH: $ssh"
}

case "${1:-}" in
  profile) do_profile "${2:?profile name}" ;;
  private) do_private ;;
  gui) do_gui ;;
  container) do_container ;;
  stop-container) do_stop_container ;;
  ssh) do_ssh ;;
  *) echo "usage: ir.sh profile <name>|private|gui|container|stop-container|ssh" >&2; exit 2 ;;
esac
