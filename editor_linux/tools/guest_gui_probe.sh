#!/usr/bin/env bash
# Run inside the temporary Ubuntu VM through the pinned SSH connection.
# Exercises the unmodified distro LibreOffice Writer GUI in an isolated Xvfb
# X11 display with a disposable guest clipboard and fresh Writer profile.
#
# Host-share inputs:
#   /mnt/host/e1m1-integrated.ttf
#   /mnt/host/gui/gui-live.fodt        (blank paragraph in E1M1 Integrated Probe 512 pt)
# Outputs under /mnt/host/gui:
#   snapshots/<step>.odt + optional <step>.clipboard.txt
#   screens/<step>.png                 (Xvfb root-window screenshots)
#   pdf/<step>.pdf, png/<step>.png     (headless conversion of saved ODTs)
#   gui_run.log, gui_environment.txt, gui_pdf_convert.log, gui_pdf_report.txt
set -euo pipefail

HOST="${HOST_SHARE:-/mnt/host}"
GUI="$HOST/gui"
FONT="$HOST/e1m1-integrated.ttf"
FODT="$GUI/gui-live.fodt"
ODT="$GUI/gui-live.odt"
DISPLAY_NUM=":99"

[ -f "$FONT" ] || { echo "missing font: $FONT" >&2; exit 2; }
[ -f "$FODT" ] || { echo "missing blank FODT fixture: $FODT" >&2; exit 2; }
mkdir -p "$GUI/screens" "$GUI/snapshots" "$GUI/pdf" "$GUI/png"
rm -rf "$GUI/screens" "$GUI/snapshots" "$GUI/pdf" "$GUI/png"
mkdir -p "$GUI/screens" "$GUI/snapshots" "$GUI/pdf" "$GUI/png"
rm -f "$GUI"/*.log "$GUI"/*.txt "$GUI"/*.err

# Ensure the installed font exists in this disposable VM user's font directory.
mkdir -p "$HOME/.local/share/fonts"
install -m 0644 "$FONT" "$HOME/.local/share/fonts/e1m1-integrated.ttf"
fc-cache -f "$HOME/.local/share/fonts" >/dev/null

# Stop any prior GUI test processes before touching the working ODT.
pkill -TERM -f soffice.bin 2>/dev/null || true
pkill -TERM -x openbox 2>/dev/null || true
pkill -TERM -f "Xvfb $DISPLAY_NUM" 2>/dev/null || true
sleep 1
rm -f "$GUI"/.~lock.* 2>/dev/null || true
rm -f "$ODT" "$GUI/gui-live-baseline.odt" "$GUI/prepare_odt.log"
rm -rf /tmp/lo-gui-profile /tmp/xvfb99.log /tmp/openbox99.log /tmp/lo-gui.log

# Prepare a fresh ODT from the empty styled FODT using a separate headless profile.
rm -rf /tmp/lo-gui-prep-profile
soffice --headless --norestore \
  -env:UserInstallation=file:///tmp/lo-gui-prep-profile \
  --convert-to odt --outdir "$GUI" "$FODT" >"$GUI/prepare_odt.log" 2>&1
[ -f "$ODT" ] || { echo "failed to prepare baseline ODT" >&2; cat "$GUI/prepare_odt.log" >&2; exit 1; }
cp "$ODT" "$GUI/gui-live-baseline.odt"
rm -f "$GUI"/.~lock.* 2>/dev/null || true

# Start a private Xvfb + openbox session.
nohup Xvfb "$DISPLAY_NUM" -screen 0 1400x1000x24 -nolisten tcp >/tmp/xvfb99.log 2>&1 &
sleep 1
export DISPLAY="$DISPLAY_NUM"
nohup openbox >/tmp/openbox99.log 2>&1 &
sleep 1
# Disposable guest-only X11 clipboard; no Mac clipboard bridge is used.
printf '' | xclip -selection clipboard -i 2>/dev/null || true

nohup soffice --norestore --nologo --nodefault --nofirststartwizard \
  -env:UserInstallation=file:///tmp/lo-gui-profile "$ODT" >/tmp/lo-gui.log 2>&1 &

WIN=""
for _ in $(seq 1 60); do
  WIN="$(xdotool search --onlyvisible --name 'gui-live.odt.*LibreOffice Writer' 2>/dev/null | head -1 || true)"
  [ -n "$WIN" ] && break
  sleep 0.5
done
if [ -z "$WIN" ]; then
  echo "Writer window did not appear" >&2
  cat /tmp/lo-gui.log >&2 || true
  exit 1
fi
xdotool windowactivate --sync "$WIN" 2>/dev/null || xdotool windowactivate "$WIN" || true
sleep 1
# Click inside the body line (not the header hover band), ensure caret at the
# document start of the empty document, then park the pointer away from UI.
xdotool mousemove 500 330 click 1
sleep 0.8
xdotool key ctrl+Home
sleep 0.5
xdotool mousemove 1300 700
sleep 1.2

snap() {
  local name="$1" want_clip="${2:-yes}"
  xdotool key ctrl+s
  sleep 1.4
  cp "$ODT" "$GUI/snapshots/$name.odt"
  import -window root "$GUI/screens/$name.png"
  if [ "$want_clip" = yes ]; then
    xdotool key ctrl+a
    sleep 0.3
    xdotool key ctrl+c
    sleep 0.7
    if ! timeout 2 xclip -o -selection clipboard >"$GUI/snapshots/$name.clipboard.txt" 2>/dev/null; then
      : >"$GUI/snapshots/$name.clipboard.txt"
    fi
    xdotool key End
    sleep 0.4
  fi
}

type_char() {
  xdotool type --delay 280 --clearmodifiers "$1"
  sleep 1.2
}

press_key() {
  xdotool key --clearmodifiers "$1"
  sleep 1.0
}

# 1. Type ^, w, ., . individually into the ordinary blank document.
snap "00-empty" no
type_char '^'; snap "01-caret" yes
type_char 'w'; snap "02-w" yes
type_char '.'; snap "03-w-dot" yes
type_char '.'; snap "04-w-dot-dot" yes

# 2. Backspace twice: first to ^w., then to ^w; two more to clear.
press_key BackSpace; snap "05-backspace-one" yes
press_key BackSpace; snap "06-backspace-two" yes
press_key BackSpace; press_key BackSpace; sleep 0.4; snap "07-cleared" no

# 3. Fresh retyping of the same four characters individually.
type_char '^'; snap "08-retype-caret" yes
type_char 'w'; snap "09-retype-w" yes
type_char '.'; snap "10-retype-w-dot" yes
type_char '.'; snap "11-retype-w-dot-dot" yes

# 4. Clear and paste ^w.. from the disposable guest X11 clipboard.
press_key ctrl+a
press_key BackSpace
snap "12-empty-before-paste" no
printf '^w..' | xclip -selection clipboard -i
sleep 0.5
press_key ctrl+v
sleep 0.8
snap "13-paste-w-dot-dot" yes

{
  echo "window_id: $WIN"
  echo "window_title: $(xdotool getwindowname "$WIN" 2>/dev/null || true)"
  echo "window_geometry: $(xdotool getwindowgeometry --shell "$WIN" 2>/dev/null | tr '\n' ' ' || true)"
  echo "display: $DISPLAY (Xvfb 1400x1000x24, openbox)"
  echo "writer_profile: file:///tmp/lo-gui-profile"
  echo "clipboard: disposable X11 clipboard inside Xvfb only"
  echo "libreoffice: $(soffice --version 2>/dev/null | head -1)"
  echo "steps: 00-empty 01-caret 02-w 03-w-dot 04-w-dot-dot 05-backspace-one 06-backspace-two 07-cleared 08-retype-caret 09-retype-w 10-retype-w-dot 11-retype-w-dot-dot 12-empty-before-paste 13-paste-w-dot-dot"
} >"$GUI/gui_run.log"

# Close GUI Writer and Xvfb before headless conversion of saved snapshots.
xdotool key ctrl+q 2>/dev/null || true
sleep 2
pkill -TERM -f soffice.bin 2>/dev/null || true
sleep 1
pkill -TERM -x openbox 2>/dev/null || true
pkill -TERM -f "Xvfb $DISPLAY_NUM" 2>/dev/null || true
sleep 1

# Convert every GUI-saved ODT snapshot with the same distro Writer headless.
rm -rf /tmp/lo-gui-headless-profile
set +e
soffice --headless --norestore \
  -env:UserInstallation=file:///tmp/lo-gui-headless-profile \
  --convert-to pdf --outdir "$GUI/pdf" "$GUI"/snapshots/*.odt \
  >"$GUI/gui_pdf_convert.log" 2>&1
PDF_RC=$?
set -e
echo "soffice_pdf_exit_code=$PDF_RC" >>"$GUI/gui_pdf_convert.log"

{
  echo "Poppler inspection and 72-dpi rasterization of GUI-saved snapshots"
  for pdf in "$GUI"/pdf/*.pdf; do
    base="$(basename "$pdf" .pdf)"
    echo "===== $base"
    pdfinfo "$pdf" | grep -E '^(Creator|Producer|Pages|Page size|File size):' || true
    echo "--- pdffonts"
    pdffonts "$pdf" || true
    echo "--- pdftotext (cat -A to show line ends)"
    pdftotext "$pdf" - 2>/dev/null | tr -d '\f' | cat -A | head -8
    pdftoppm -png -r 72 -singlefile "$pdf" "$GUI/png/$base"
    echo "--- png"
    file "$GUI/png/$base.png"
    ls -l "$GUI/png/$base.png"
  done
} >"$GUI/gui_pdf_report.txt" 2>"$GUI/gui_pdf_report.err"

{
  echo "hostname: $(hostname)"
  echo "os: $(. /etc/os-release; echo "$PRETTY_NAME")"
  echo "machine: $(uname -m)"
  echo "kernel: $(uname -r)"
  echo "libreoffice-writer package: $(dpkg-query -W -f='${Version}' libreoffice-writer)"
  echo "xvfb package: $(dpkg-query -W -f='${Version}' xvfb)"
  echo "xdotool package: $(dpkg-query -W -f='${Version}' xdotool)"
  echo "xclip package: $(dpkg-query -W -f='${Version}' xclip)"
  echo "imagemagick package: $(dpkg-query -W -f='${Version}' imagemagick)"
  echo "openbox package: $(dpkg-query -W -f='${Version}' openbox)"
  echo "font sha256: $(sha256sum "$FONT" | awk '{print $1}')"
  echo "screenshots: $(ls "$GUI/screens"/*.png | wc -l) PNG files at 1400x1000"
  echo "X session / GUI: isolated Xvfb :99 + openbox only; no Mac GUI or Mac clipboard"
} >"$GUI/gui_environment.txt"

echo "GUI probe complete; outputs in $GUI"
