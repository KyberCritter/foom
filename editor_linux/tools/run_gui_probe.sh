#!/usr/bin/env bash
# Host-side orchestrator for the live GUI Writer probe inside the running VM.
# Uses the same pinned host key / throwaway identity as tools/run_probe.sh.
set -euo pipefail

ROOT="$(cd "$(dirname "$0")/../.." && pwd)"
PROJECT="$ROOT/editor_linux"
if [[ -n "${PY:-}" ]]; then
  python_cmd=("$PY")
else
  python_cmd=(uv run --locked --project "$ROOT" python)
fi
VM_DIR="${VM_DIR:?set VM_DIR to the temporary VM directory}"
VM_IP="${VM_IP:-192.168.64.2}"
SHARE="${SHARE:-$VM_DIR/host_share}"
SSH_KEY="${SSH_KEY:-$VM_DIR/id_ed25519}"
KNOWN_HOSTS="${KNOWN_HOSTS:-$VM_DIR/known_hosts}"
export PYTHONDONTWRITEBYTECODE=1

# Pin or verify the guest SSH host key from the trusted virtiofs share.
"${python_cmd[@]}" "$PROJECT/tools/pin_host_key.py" \
  --share "$SHARE" --host "$VM_IP" --known-hosts "$KNOWN_HOSTS"

SSH_OPTS=(
  -F /dev/null
  -i "$SSH_KEY"
  -o IdentitiesOnly=yes
  -o BatchMode=yes
  -o StrictHostKeyChecking=yes
  -o UserKnownHostsFile="$KNOWN_HOSTS"
  -o GlobalKnownHostsFile=/dev/null
  -o UpdateHostKeys=no
  -o HostKeyAlgorithms=ssh-ed25519
  -o PubkeyAcceptedAlgorithms=ssh-ed25519
  -o ControlMaster=no
  -o ControlPath=none
  -o ConnectTimeout=10
  -o LogLevel=ERROR
)

mkdir -p "$SHARE/gui"

# Build the existing integrated font from source into the temp share.
"${python_cmd[@]}" "$ROOT/view_font/integrated.py" "$SHARE/e1m1-integrated.ttf" | tee "$SHARE/gui_font_build.log"

# Blank FODT fixture: one empty paragraph already styled in the installed font
# at 512 pt on a Letter page with 0.5 in margins.
PYTHONPATH="$PROJECT/tools" "${python_cmd[@]}" - "$SHARE/gui/gui-live.fodt" <<'PY'
import sys
from pathlib import Path
from make_documents import make_fodt
Path(sys.argv[1]).write_text(make_fodt(""), encoding="utf-8")
PY

# Run the isolated Xvfb/openbox Writer GUI sequence inside the VM.
ssh "${SSH_OPTS[@]}" "ubuntu@$VM_IP" 'bash -s' < "$PROJECT/tools/guest_gui_probe.sh"

# Analyze saved snapshots/screenshots/logs on the host and write text JSON.
"${python_cmd[@]}" "$PROJECT/tools/analyze_gui_outputs.py" \
  --share "$SHARE" --output "$PROJECT/results/linux_libreoffice_writer_live_gui.json"
