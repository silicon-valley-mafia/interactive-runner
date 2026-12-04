#!/usr/bin/env bash
# Host-side glue for the interactive runner (GitHub Actions).
#   ir.sh profile <name>     run profiles/<name>/setup.sh (if any), export IR_EXEC_HOOK from profiles/<name>/exec.sh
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

do_container() {
  [ -n "${IR_IMAGE:-}" ] || { echo "no image: commands run on the runner itself"; return 0; }
  local name="irun-${IR_SESSION:-x}"
  local cli="${IR_CONTAINER_CLI:-docker}"
  local ws="${GITHUB_WORKSPACE:-$PWD}" st="${IR_STATE:?IR_STATE not set}"
  local user_args=()
  if [ -n "${IR_CONTAINER_USER:-}" ]; then user_args=(--user "$IR_CONTAINER_USER"); fi
  echo "pulling $IR_IMAGE"
  "$cli" pull -q "$IR_IMAGE"
  # same paths inside and out: the workspace + the session state dir ($IR_FILES, $IR_ENV, command copies).
  # NOT all of RUNNER_TEMP: the worker's branch checkout (with the job token in its git config) stays outside.
  mkdir -p "$st"
  # shellcheck disable=SC2086
  "$cli" run -d --name "$name" "${user_args[@]}" -v "$ws:$ws" -v "$st:$st" -w "$ws" \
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
  tmate -a "$keys" -S /tmp/tmate.sock new-session -d -c "${IR_WORKDIR:-$HOME}" "PATH=$HOME/bin:\$PATH bash -l"
  tmate -S /tmp/tmate.sock wait tmate-ready
  local ssh; ssh=$(tmate -S /tmp/tmate.sock display -p '#{tmate_ssh}')
  echo "$ssh" > "${RUNNER_TEMP:-/tmp}/irun-ssh.txt"
  genv IR_SSH_FILE "${RUNNER_TEMP:-/tmp}/irun-ssh.txt"
  {
    echo "### SSH (only ${GITHUB_ACTOR}'s GitHub SSH keys work)"
    echo '```'; echo "$ssh"; echo '```'
    echo "Type \`irun-shell\` to get the same shell the commands use."
  } >> "${GITHUB_STEP_SUMMARY:-/dev/null}"
  echo "SSH: $ssh"
}

case "${1:-}" in
  profile) do_profile "${2:?profile name}" ;;
  container) do_container ;;
  stop-container) do_stop_container ;;
  ssh) do_ssh ;;
  *) echo "usage: ir.sh profile <name>|container|stop-container|ssh" >&2; exit 2 ;;
esac
