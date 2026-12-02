#!/usr/bin/env bash
# Installs MGSOne Frame VR on a Valve Steam Frame as an ordinary Steam library entry.
#
#   ./install-mgsone.sh                          on the Frame itself (a terminal or SSH)
#   ./install-mgsone.sh --frame steamos@frame.local
#                                                from a computer that can SSH to the Frame
#   ./install-mgsone.sh --uninstall              removes the library entry and the install folder
#                                                (your disc import, saves and settings stay)
#
# Options (before or after --frame):
#   --dir PATH       install folder (default ~/Games/MGSOneFrame)
#   --title NAME     library title (default "MGSOne Frame VR")
#   --discs CUE1 CUE2   import your two USA v1.0 discs right away
#
# The game itself comes from your own two Metal Gear Solid USA v1.0 discs
# (SLUS-00594 and SLUS-00776). No game data is in this download.
set -euo pipefail

here="$(cd "$(dirname "$0")" && pwd)"
name="MGSOne Frame VR"
install_dir="$HOME/Games/MGSOneFrame"
steam_root="$HOME/.local/share/Steam"
profile="${XDG_DATA_HOME:-$HOME/.local/share}/mgs-recomp-frame"
discs=()
uninstall=0

say() { printf '%s\n' "$*"; }
die() { printf 'install-mgsone: %s\n' "$*" >&2; exit 1; }

# ---- from a computer: run it on the Frame --------------------------------------
if [[ "${1:-}" == "--frame" ]]; then
    target="${2:-}"
    [[ -n "$target" ]] || die "--frame needs the headset's SSH address, like steamos@frame.local"
    shift 2
    tmp="/tmp/mgsone-install-$$"
    say "Copying the package to $target ..."
    ssh -n "$target" "mkdir -p $tmp"
    scp -q -r "$here"/. "$target:$tmp/"
    args=""
    for a in "$@"; do args+=" $(printf '%q' "$a")"; done
    status=0
    ssh -t "$target" "bash $tmp/install-mgsone.sh$args" || status=$?
    ssh -n "$target" "rm -rf $tmp"
    exit $status
fi

while [[ $# -gt 0 ]]; do
    case "$1" in
        --dir) install_dir="${2:?--dir needs a path}"; shift 2 ;;
        --title) name="${2:?--title needs a name}"; shift 2 ;;
        --discs) discs=("${2:?--discs needs two CUE or BIN paths}" "${3:?--discs needs two CUE or BIN paths}"); shift 3 ;;
        --uninstall) uninstall=1; shift ;;
        *) die "unknown option $1" ;;
    esac
done

[[ "$(uname -m)" == "aarch64" && -d "$steam_root" ]] \
    || die "run this on the Steam Frame (or use --frame steamos@<headset> from a computer)"

game_running() { pgrep -f '[r]eaper SteamLaunch' >/dev/null 2>&1; }
helper="$install_dir/steam/steam_shortcut.py"
[[ -f "$helper" ]] || helper="$here/steam/steam_shortcut.py"

# ---- uninstall -----------------------------------------------------------------
if [[ $uninstall -eq 1 ]]; then
    game_running && die "a game is running; quit it first (Steam restarts to drop the entry)"
    appid="$(python3 "$helper" appid "$name" 2>/dev/null || true)"
    python3 "$helper" remove "$name"
    if [[ -n "$appid" ]]; then
        python3 - "$appid" <<'PY'
import glob, json, os, sys
app = sys.argv[1]
path = os.path.expanduser("~/.config/openvr/config/steamvr.vrsettings")
try:
    data = json.load(open(path))
    if data.pop("steam.app." + app, None) is not None:
        json.dump(data, open(path, "w"), indent=3)
except (OSError, ValueError):
    pass
for f in glob.glob(os.path.expanduser("~/.config/openvr/config/openxr/steam.app.%s_*_binding.json" % app)):
    os.remove(f)
PY
    fi
    rm -rf "$install_dir"
    rmdir "$(dirname "$install_dir")" 2>/dev/null || true
    say "$name is gone from the library. Your disc import, saves and settings are still in $profile."
    exit 0
fi

[[ -x "$here/bin/mgs-runtime" ]] || die "no bin/mgs-runtime next to this script"
game_running && die "a game is running; quit it first (Steam restarts once during the install)"
command -v python3 >/dev/null || die "python3 is needed"

# ---- files ---------------------------------------------------------------------
say "Installing to $install_dir ..."
mkdir -p "$install_dir"
# keep the folder's own steam helper; replace everything else in place (your profile lives elsewhere)
for item in bin scripts licenses config steam README.md THIRD_PARTY_NOTICES.md build-info.json package-manifest.json; do
    [[ -e "$here/$item" ]] || continue
    rm -rf "$install_dir/$item"
    cp -r "$here/$item" "$install_dir/$item"
done
chmod +x "$install_dir/bin/"* "$install_dir/scripts/launch_steam_frame.sh"

# ---- your discs ----------------------------------------------------------------
if [[ ${#discs[@]} -eq 2 ]]; then
    say "Importing your discs (this takes a few minutes) ..."
    "$install_dir/scripts/launch_steam_frame.sh" import "${discs[@]}"
elif [[ -f "$profile/installation.json" ]]; then
    say "Using the disc import already in $profile."
else
    say "Next: import your two Metal Gear Solid USA v1.0 discs once:"
    say "  $install_dir/scripts/launch_steam_frame.sh import '/path/disc1.cue' '/path/disc2.cue'"
fi

# ---- the library entry ---------------------------------------------------------
say "Adding $name to the Steam library (Steam restarts for a moment) ..."
python3 "$install_dir/steam/steam_shortcut.py" add "$name" "$install_dir/scripts/launch_steam_frame.sh" "$install_dir" \
    --vr

cat <<EOF

Done. Start "$name" from your Steam library; it opens in VR.
Disc import, saves and settings: $profile
EOF
