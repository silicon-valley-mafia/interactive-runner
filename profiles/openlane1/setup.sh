# OpenLane 1 profile setup: runs on the runner before the session (see docs/OPENLANE.md).
# - clones OpenLane 1 at a pinned commit and enables the open PDK with its own `make pdk` (ciel), or points
#   PDK_ROOT at a private source (licensed kit) when IR_OL_PDK_FROM_PRIVATE is set (R1)
# - switches the session to ONE long-lived OpenLane container with the same mounts / user / PDK options as
#   OpenLane's own `make mount` / `make test`, so tool state persists between commands
# Settings (optional file <design folder>/irun-openlane.env, one NAME=value per line):
#   IR_OL_PDK=sky130A   IR_OL1_REF=<commit>   IR_OL_TAG=<run tag, default = session name>
#   IR_OL_PDK_FROM_PRIVATE=<sub folder of the private source that is the PDK_ROOT ("." = its top)>
set -euo pipefail
P="${IR_PROFILE_DIR:?}"
# optional per-design settings: <design folder>/irun-openlane.env, lines IR_OL...=value (nothing else is read)
envf="${IR_WORKDIR:-.}/irun-openlane.env"
if [ -f "$envf" ]; then
  while IFS= read -r line || [ -n "$line" ]; do
    case "$line" in ""|"#"*) continue;; esac
    k=${line%%=*}; v=${line#*=}
    case "$k" in IR_OL[A-Z0-9_]*) ;; *) echo "::warning::irun-openlane.env: ignored '$k' (only IR_OL... names)"; continue;; esac
    case "$k" in *[!A-Z0-9_]*) echo "::warning::irun-openlane.env: bad name '$k'"; continue;; esac
    export "$k=$v"; echo "setting $k=$v (from irun-openlane.env)"
  done < "$envf"
fi
: "${IR_OL_PDK:=sky130A}" "${IR_OL1_REF:=ff5509f65b17bfa4068d5336495ab1718987ff69}" "${IR_OL_TAG:=${IR_SESSION:?}}"
OL1_DIR="$HOME/OpenLane"
genv() { echo "$1=$2" >> "${GITHUB_ENV:-/dev/null}"; export "$1=$2"; }

case "$IR_OL_TAG" in *[!A-Za-z0-9._-]*|"") echo "::error::IR_OL_TAG may only use A-Z a-z 0-9 . _ -"; exit 1;; esac
chmod +x "$P"/bin/* 2>/dev/null || true   # files committed through the API carry no exec bit

if [ ! -d "$OL1_DIR/.git" ]; then git clone --quiet https://github.com/The-OpenROAD-Project/OpenLane "$OL1_DIR"; fi
git -C "$OL1_DIR" checkout --quiet "$IR_OL1_REF"
echo "OpenLane 1 @ $(git -C "$OL1_DIR" rev-parse --short HEAD)"
img=$(cd "$OL1_DIR" && make -s -f Makefile -f "$P/ci.mk" ci_image)

if [ -n "${IR_OL_PDK_FROM_PRIVATE:-}" ]; then
  [ -n "${IR_PRIVATE_DIR:-}" ] || { echo "::error::IR_OL_PDK_FROM_PRIVATE needs private_repo"; exit 1; }
  priv=$(realpath -m "$IR_PRIVATE_DIR")   # normalised: a trailing / or a symlink must not refuse a valid kit
  pdk_root=$(realpath -m "$priv/$IR_OL_PDK_FROM_PRIVATE")
  case "$pdk_root/" in "$priv"/*) ;; *) echo "::error::IR_OL_PDK_FROM_PRIVATE leaves the private source"; exit 1;; esac
  [ -d "$pdk_root/$IR_OL_PDK" ] || echo "::warning::$IR_OL_PDK_FROM_PRIVATE has no folder $IR_OL_PDK (PDK=$IR_OL_PDK)"
  pdk_mount=""   # ir.sh already mounts the private source read-only at the same path
  echo "PDK: private source, PDK_ROOT=$pdk_root (read-only)"
else
  (cd "$OL1_DIR" && make pdk PDK="$IR_OL_PDK")
  pdk_root=$(realpath "$HOME/.ciel")
  pdk_mount="-v $pdk_root:$pdk_root"
  echo "PDK: $IR_OL_PDK via ciel, PDK_ROOT=$pdk_root"
fi

# the same options OpenLane's Makefile builds (ENV_START), minus --rm/-ti; X11 is added by ir.sh when gui is on
genv IR_IMAGE "$img"
genv IR_CONTAINER_USER "$(id -u):$(id -g)"
genv IR_CONTAINER_OPTIONS "-v $OL1_DIR:/openlane -v $OL1_DIR/designs:/openlane/install $pdk_mount -e PDK_ROOT=$pdk_root -e PDK=$IR_OL_PDK -e HOME=/tmp --network host --security-opt seccomp=unconfined"
genv IR_OL_TOOL openlane1
genv IR_OL_PDK "$IR_OL_PDK"
genv IR_OL_PDK_ROOT "$pdk_root"
genv IR_OL_TAG "$IR_OL_TAG"
genv IR_OL1_COMMIT "$(git -C "$OL1_DIR" rev-parse HEAD)"
echo "image $img; run tag $IR_OL_TAG; design folder = workdir ${IR_WORKDIR:-.}"
