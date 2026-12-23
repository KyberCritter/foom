#!/usr/bin/env bash
# Run inside the temporary Ubuntu Linux VM through SSH.
# Expects the host-shared directory mounted at /mnt/host containing:
#   e1m1-integrated.ttf, docs/*.fodt
# Writes source-readable logs, PDFs and 72-dpi PNGs into /mnt/host/out.
set -euo pipefail

HOST="${HOST_SHARE:-/mnt/host}"
FONT="$HOST/e1m1-integrated.ttf"
DOCS="$HOST/docs"
OUT="$HOST/out"

if [ ! -f "$FONT" ]; then
  echo "missing font: $FONT" >&2
  exit 2
fi
if ! ls "$DOCS"/*.fodt >/dev/null 2>&1; then
  echo "missing FODT documents in $DOCS" >&2
  exit 2
fi
mkdir -p "$OUT"
rm -f "$OUT"/*.pdf "$OUT"/*.png "$OUT"/soffice-convert.log \
      "$OUT"/pdf_report.txt "$OUT"/pdf_report.err "$OUT"/linux_environment.txt

# Install only into this disposable VM user's font directory. No host/Mac
# font installation or system-wide fontconfig change is made.
mkdir -p "$HOME/.local/share/fonts"
install -m 0644 "$FONT" "$HOME/.local/share/fonts/e1m1-integrated.ttf"
fc-cache -f "$HOME/.local/share/fonts" >/dev/null

{
  echo "hostname: $(hostname)"
  echo "uname: $(uname -a)"
  # shellcheck disable=SC1091
  . /etc/os-release
  echo "os: ${PRETTY_NAME:-unknown}"
  echo "machine: $(uname -m)"
  echo "soffice: $(soffice --version 2>/dev/null | head -1)"
  echo "libreoffice-writer package: $(dpkg-query -W -f='${Version}' libreoffice-writer)"
  echo "libreoffice-core package: $(dpkg-query -W -f='${Version}' libreoffice-core)"
  echo "fontconfig package: $(dpkg-query -W -f='${Version}' fontconfig)"
  echo "fontconfig_list_begin"
  fc-list | grep -i 'E1M1 Integrated Probe' | sed 's/^/  /' || true
  echo "fontconfig_list_end"
  echo "fontconfig_match_begin"
  fc-match 'E1M1 Integrated Probe' | sed 's/^/  /'
  echo "fontconfig_match_end"
  echo "font sha256: $(sha256sum "$FONT" | awk '{print $1}')"
  echo "X session / GUI: none (headless Writer batch layout and PDF export)"
} >"$OUT/linux_environment.txt"

rm -rf /tmp/lo-profile-e1m1
set +e
timeout 240 soffice --headless --norestore \
  -env:UserInstallation=file:///tmp/lo-profile-e1m1 \
  --convert-to pdf --outdir "$OUT" "$DOCS"/*.fodt \
  >"$OUT/soffice-convert.log" 2>&1
SOFFICE_RC=$?
set -e
echo "soffice_exit_code=$SOFFICE_RC" >>"$OUT/soffice-convert.log"
if [ "$SOFFICE_RC" -ne 0 ]; then
  cat "$OUT/soffice-convert.log" >&2
  exit "$SOFFICE_RC"
fi

{
  echo "Poppler PDF inspection and 72-dpi rasterization"
  echo "command: pdffonts / pdfinfo / pdftotext / pdftoppm -png -r 72 -singlefile"
  for pdf in "$OUT"/*.pdf; do
    base="$(basename "$pdf" .pdf)"
    echo "===== $base"
    pdfinfo "$pdf" | grep -E '^(Creator|Producer|Pages|Page size|PDF version|File size):' || true
    echo "--- pdffonts"
    pdffonts "$pdf" || true
    echo "--- pdftotext (cat -A to show line ends)"
    pdftotext "$pdf" - 2>/dev/null | tr -d '\f' | cat -A | head -6
    pdftoppm -png -r 72 -singlefile "$pdf" "$OUT/$base"
    echo "--- png"
    file "$OUT/$base.png"
    ls -l "$OUT/$base.png"
  done
} >"$OUT/pdf_report.txt" 2>"$OUT/pdf_report.err"

echo "guest probe complete; outputs in $OUT"
