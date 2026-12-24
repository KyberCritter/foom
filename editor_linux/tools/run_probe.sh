#!/usr/bin/env bash
# Host-side orchestrator for the running temporary Linux VM.
# Requires: VM_DIR pointing at the prepared/running VM directory (with
# id_ed25519 and host_share), and the VM reachable over SSH.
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

# Pin or verify the guest SSH host key from the trusted virtiofs share before
# connecting. There is no StrictHostKeyChecking=no path in this runner.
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

mkdir -p "$SHARE/docs" "$SHARE/out"

# Build the existing source-only integrated font into the temporary share.
# Nothing is written under view_font/ or motion_font/ (PYTHONDONTWRITEBYTECODE=1).
"${python_cmd[@]}" "$ROOT/view_font/integrated.py" "$SHARE/e1m1-integrated.ttf" | tee "$SHARE/font-build.log"

# Generate the ordinary-text FODT documents read by LibreOffice Writer.
"${python_cmd[@]}" "$PROJECT/tools/make_documents.py" --output-dir "$SHARE/docs"

# Install the font user-locally inside the disposable VM, convert FODT -> PDF
# with distro LibreOffice Writer (headless), inspect PDFs, rasterize 72 dpi PNGs.
ssh "${SSH_OPTS[@]}" "ubuntu@$VM_IP" 'bash -s' < "$PROJECT/tools/guest_probe.sh"

# Analyze text logs and PNG pixels on the host; results JSON is text-only.
"${python_cmd[@]}" "$PROJECT/tools/analyze_outputs.py" \
  --share "$SHARE" --output "$PROJECT/results/linux_libreoffice_writer.json"
