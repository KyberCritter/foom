# Linux editor test — E1M1 integrated viewport in LibreOffice Writer

This directory records two tiers of **local Linux editor evidence** for the existing source-built `view_font/integrated.py` font in the distro-packaged, unmodified **LibreOffice Writer**:

1. **Batch Writer layout and PDF export** in a headless Writer process (`results/linux_libreoffice_writer.json`, 13 checks).
2. **Live GUI Writer typing** in an isolated guest Xvfb/X11 session: individual `^`, `w`, `.`, `.` key presses, Backspace, fresh retyping, and paste from a disposable guest-only clipboard (`results/linux_libreoffice_writer_live_gui.json`, 15 checks).

All work ran inside a local temporary Ubuntu arm64 VM. No Mac GUI, Mac clipboard, user editor preferences, plugin, Writer behavior change, global install, or external upload was involved.

## Result

| Question | Result |
| --- | --- |
| Was a local Linux environment reachable on this Mac without global installs? | Yes. Apple Virtualization.framework was driven from a temporary, ad-hoc-signed Swift helper; no Docker, QEMU, Tart, Lima, paid cloud, or global install was used. |
| Was the guest SSH host key pinned through a trusted path? | Yes. Cloud-init wrote the guest's `/etc/ssh/ssh_host_ed25519_key.pub` into the host-owned virtiofs share; `tools/pin_host_key.py` validated it, wrote `known_hosts` in the temp VM directory, and every SSH call uses `StrictHostKeyChecking=yes` + that file (no checking disabled). Pinned fingerprint: `SHA256:hSPpSPw4VUjH8twlkKQspzqs05FrATejGzAtkY6mXdI`. A mismatched `known_hosts` test refused to connect. |
| Did unmodified Linux LibreOffice Writer use the font? | Yes. Ubuntu 24.04.5 arm64, distro `libreoffice-writer` 4:24.2.7-0ubuntu0.24.04.7 / LibreOffice 24.2.7.2. Fontconfig matched `E1M1 Integrated Probe`; all five FODT documents converted as Writer documents with `writer_pdf_Export`. |
| Did the PDFs embed the font? | Yes. Each non-empty PDF is 1 page, Creator `Writer`, Producer `LibreOffice 24.2`, and embeds Type 3 (`Custom`) and TrueType (`WinAnsi`) subsets of `E1M1IntegratedProbe`, each `emb yes sub yes uni yes`. |
| Did Writer lay out the 32-column viewport and color layers? | Yes, at 72-dpi rasterization: viewport rectangle `(36,36)-(548,292)` = **512×256 px**; non-background count **131,072 = 512×256** for `^`, `^w`, `^w..`, `^www`; top colors match the font palette: sky `(31,41,48)`, floor `(56,48,41)`, wall `(171,135,99)`, plus antialiasing colors. |
| Does the rendered viewport change with movement state in batch export? | Yes. `^w` vs `^w..` differs in **1,456 px**; `^` vs `^w` in 112 px; `^w..` vs `^www` in 320 px; `^www` vs fifth-tick case in 1,572 px. |
| Did live GUI Writer typing work? | Yes, under Xvfb in the VM. Typing `^`, `w`, `.`, `.` individually changed the viewport by 112 / 944 / 528 PDF-raster pixels and updated the saved ODT text at every step. The Xvfb screenshots changed by 2,584 / 1,924 / 1,180 pixels. |
| Did Backspace, fresh retyping, and paste work? | Yes. Backspace from `^w..` reverted first to `^w.` then `^w`, each **pixel-identical** to the originally typed state; two more Backspaces returned a blank page. Freshly retyping `^w..` and pasting `^w..` from the disposable guest X11 clipboard were both **pixel-identical** to the first typed `^w..` snapshot. |
| Were caret/editing failures around ligature glyphs observed? | **No editing failure was observed** for end-of-document typing, Backspace from the end, Ctrl+A/Ctrl+C, clearing, or paste. The caret's own geometry/blink was not asserted, and mid-viewport clicks/deletions inside the ligature were not tested. |

All 13 batch checks in [`results/linux_libreoffice_writer.json`](results/linux_libreoffice_writer.json) and all 15 live-GUI checks in [`results/linux_libreoffice_writer_live_gui.json`](results/linux_libreoffice_writer_live_gui.json) pass. Text-only logs from both runs are in [`results/`](results/). PDFs, PNGs, screenshots, ODT snapshots, keys, and VM disk artifacts remain only in the temporary VM directory and are not copied into the repository.

## Environment and tool findings

Host Mac observed:

- macOS 27.3 arm64, 16 GiB RAM, ~309 GiB free, `kern.hv_support=1`, Apple Swift 6.4.4 / Apple Clang 21.
- Initially none of `qemu-system-aarch64`, `qemu-img`, `vz`, `utmctl`, `limactl`, `colima`, `podman`, `docker`, `container`, `nerdctl`, `tart`, `lume`, `multipass`, `prlctl`, `VBoxManage`, or `virtualbuddy` were in `PATH`; no VM applications were present in `/Applications`.

Local temporary VM used:

- **Hypervisor:** Apple Virtualization.framework, launched headlessly by [`tools/vz_runner.swift`](tools/vz_runner.swift), compiled into the temp VM directory and ad-hoc signed with `com.apple.security.virtualization`. No Developer ID, permission dialog, GUI window, or system extension was needed.
- **Guest image:** Ubuntu 24.04.5 LTS (Noble) cloud image, arm64, 4 vCPU, 6 GiB RAM, 20 GiB raw disk. Pinned image URL and SHA-256 are in [`tools/prepare_vm.py`](tools/prepare_vm.py). The qcow2 image was converted locally to raw in the temp directory (including compressed qcow2 clusters); nothing was uploaded.
- **Guest kernel:** `Linux editor-linux-test 6.8.0-155-generic #155-Ubuntu SMP PREEMPT_DYNAMIC ... aarch64`.
- **Guest packages:** `libreoffice-writer` and `libreoffice-core` `4:24.2.7-0ubuntu0.24.04.7` (`LibreOffice 24.2.7.2 420(Build:2)`), Poppler utilities, fontconfig `2.15.0-1.1ubuntu2`, Python 3, OpenSSH server. For the isolated GUI pass only: `xvfb` `2:21.1.12-1ubuntu1.9`, `xdotool` `1:3.20160805.1-5build1`, `xclip` `0.13-3`, ImageMagick `8:6.9.12.98+dfsg1-5.2build2`, Openbox `3.6.1-12build5`. No LibreOffice extensions, macros, fonts, or settings were injected.
- **Sharing/access and host-key pinning:** a virtiofs share (`hostshare`) mounted at `/mnt/host`; SSH on the VM's NAT address `192.168.64.2` with a throw-away identity generated inside the temp VM directory. Cloud-init wrote the guest's ed25519 public host key and its fingerprint into the trusted virtiofs share. [`tools/pin_host_key.py`](tools/pin_host_key.py) validated that single `ssh-ed25519` key, wrote `$VM_DIR/known_hosts`, confirmed the pin with `ssh-keygen -F`, and checks it on every run. Both `run_probe.sh` and `run_gui_probe.sh` require that matching pinned entry and connect with `StrictHostKeyChecking=yes`, `UserKnownHostsFile=$VM_DIR/known_hosts`, `GlobalKnownHostsFile=/dev/null`, `UpdateHostKeys=no`, `HostKeyAlgorithms=ssh-ed25519`, `IdentitiesOnly=yes`, `BatchMode=yes`, and `-F /dev/null`. There is no host-check-disabling option in the runners. A deliberately mismatched `known_hosts` test exited before any SSH connection and left the wrong pin unchanged. Cloud-init configured the image's existing default `ubuntu` user (no new external/cloud account and no Mac account). The pinned host fingerprint was `SHA256:hSPpSPw4VUjH8twlkKQspzqs05FrATejGzAtkY6mXdI`.
- **Font installation scope:** copied only into the disposable VM user's `~/.local/share/fonts/`; no Mac font installation, system-wide fontconfig change, or user editor session was touched.
- **Live GUI isolation:** Xvfb `:99` at 1400×1000×24 with Openbox, a fresh Writer profile at `file:///tmp/lo-gui-profile`, and a disposable X11 clipboard existing only inside Xvfb. No Mac GUI application, WindowServer window, Mac clipboard, or host keychain was touched.

## Font under test

Built from the existing source, without editing `view_font/`, `motion_font/`, or the oracle:

```sh
# from the repository root
PYTHONDONTWRITEBYTECODE=1 editor_linux/.venv/bin/python \
  view_font/integrated.py "$VM_DIR/host_share/e1m1-integrated.ttf"
```

Observed output:

```text
ticks=4 graph_states=121 coordinates=81 selectors=2592 outlines=167 bytes=74596
```

Generated font artifact (temporary only; not in repo):

```text
family: E1M1 Integrated Probe
bytes:  74596
sha256: 91acb162d06a2c6c707969a6e989d092b59cc2e8ecdcf29f2367875e71e2fa69
```

Source state used for the build (files owned by other agents; read-only use here):

```text
0bfd1c5ffb12238ba8d07ad6d55fa24d5f13672b0bbbdd2aae64c4a9ed5328af  view_font/integrated.py
e688aac3f0c485399dc5bb32943e4f446e52b1ebd2ec6b8e33038892c7aa8bc4  view_font/view.py
94753f2c65f0e8a00bf3f7a243552726f12ca9d114d09a648e97a7de8e8c62e5  view_font/sector.py
3d5f3587ff67f7377ec955581c411d0b070719cf668700d9260e66772ceaf707  motion_font/model.py
```

`view_font/integrated.py` reads the local `DOOM1.WAD` at build time. The resulting WAD-derived font was transferred only to the local temporary VM and was not uploaded anywhere. It is not stored in this repository.

## What was run inside the VM

1. **Font discovery.** After `fc-cache -f ~/.local/share/fonts`:

   ```text
   /home/ubuntu/.local/share/fonts/e1m1-integrated.ttf: E1M1 Integrated Probe:style=Regular
   e1m1-integrated.ttf: "E1M1 Integrated Probe" "Regular"
   ```

2. **Ordinary Writer documents.** Host-generated FODT files (plain-text XML documents) contained one ordinary text paragraph each in `E1M1 Integrated Probe` at 512 pt on a Letter page with 0.5 in margins:

   | File | Paragraph text |
   | --- | --- |
   | `spawn.fodt` | `^` |
   | `w.fodt` | `^w` |
   | `w-dot-dot.fodt` | `^w..` |
   | `www.fodt` | `^www` |
   | `fifth-tick.fodt` | `^wwwww` |

   No special font feature settings were supplied to Writer; it used its ordinary defaults (including default ligatures).

3. **Writer conversion.** The actual guest command was:

   ```sh
   soffice --headless --norestore \
     -env:UserInstallation=file:///tmp/lo-profile-e1m1 \
     --convert-to pdf --outdir /mnt/host/out /mnt/host/docs/*.fodt
   ```

   Conversion log (full text in [`results/soffice-convert.log`](results/soffice-convert.log)):

   ```text
   convert /mnt/host/docs/fifth-tick.fodt as a Writer document -> /mnt/host/out/fifth-tick.pdf using filter : writer_pdf_Export
   convert /mnt/host/docs/spawn.fodt as a Writer document -> /mnt/host/out/spawn.pdf using filter : writer_pdf_Export
   convert /mnt/host/docs/w-dot-dot.fodt as a Writer document -> /mnt/host/out/w-dot-dot.pdf using filter : writer_pdf_Export
   convert /mnt/host/docs/w.fodt as a Writer document -> /mnt/host/out/w.pdf using filter : writer_pdf_Export
   convert /mnt/host/docs/www.fodt as a Writer document -> /mnt/host/out/www.pdf using filter : writer_pdf_Export
   soffice_exit_code=0
   ```

4. **PDF inspection.** `pdfinfo`, `pdffonts`, `pdftotext` and `pdftoppm -png -r 72 -singlefile` ran on each PDF inside the VM. Full stdout is in [`results/pdf_report.txt`](results/pdf_report.txt).

   - Every PDF: `Creator: Writer`, `Producer: LibreOffice 24.2`, `Pages: 1`, `Page size: 612 x 792 pts (letter)`.
   - Every PDF embeds both:
     - `BAAAAA+E1M1IntegratedProbe  Type 3  Custom  yes yes yes`
     - `CAAAAA+E1M1IntegratedProbe  TrueType  WinAnsi  yes yes yes`
   - `pdftotext` recovers `^`, `^w`, `^w..`, `^www` respectively. For `^wwwww`, the bounded four-tick font leaves the fifth `w` as its visible command-marker glyph, so `pdftotext` prints a separate `w` line and `^wwww`; all five `w` characters are still present, just not contiguous. The PDF text remains the original backing text, not a rendered viewport description.
   - `pdftotext` on stderr emitted glyph-name parsing warnings (`Could not parse ligature component "wall_..."`); stdout text extraction and PDF rendering succeeded. These warnings are recorded in the run (402 stderr lines) and are a font-name/ligature quirk, not a Writer failure.

5. **Raster evidence (72 dpi → 1 px per pt, page 612×792).**

   | Input | Non-background px | Viewport bbox (x0,y0,x1,y1) | Distinct RGB | Dominant non-white colors |
   | --- | ---: | --- | ---: | --- |
   | `^` | 131,072 | `(36,36,548,292)` | 6 | sky 49,488; floor 49,552; wall 30,608 |
   | `^w` | 131,072 | `(36,36,548,292)` | 6 | sky 49,488; floor 49,504; wall 30,608 |
   | `^w..` | 131,072 | `(36,36,548,292)` | 6 | sky 49,152; floor 48,784; wall 31,888 |
   | `^www` | 131,072 | `(36,36,548,292)` | 6 | sky 49,120; floor 48,736; wall 32,096 |
   | `^wwwww` | 131,252 | `(36,36,560,292)` | 7 | sky 48,832; floor 48,496; wall 32,464 |

   The sky/floor/wall counts are exactly the CPAL entries in the font: sky `(0.12, 0.16, 0.19)` → `(31,41,48)`, floor `(0.22, 0.19, 0.16)` → `(56,48,41)`, wall `(0.67, 0.53, 0.39)` → `(171,135,99)`; the remaining colors are antialiased boundary pixels. The fifth-tick case extends to x=560 because the unconsumed fifth command remains as a small visible marker after the 32-column viewport.

   Pixel differences between rendered pages:

   | Comparison | Differing pixels | Difference bbox |
   | --- | ---: | --- |
   | `^` vs `^w` | 112 | `(164,129,548,209)` |
   | `^w` vs `^w..` | 1,456 | `(52,128,516,212)` |
   | `^w..` vs `^www` | 320 | `(100,128,548,212)` |
   | `^` vs `^w..` | 1,568 | `(52,128,548,212)` |
   | `^w` vs `^www` | 1,616 | `(52,128,548,212)` |
   | `^www` vs `^wwwww` | 1,572 | `(36,127,560,292)` |

   The `^w` vs `^w..` differing-pixel count of **1,456** matches the number reported for the earlier CoreText bitmap check in `view_font/README.md`. That is consistent with the same two viewport states reaching the rasterizer, not a claim that Linux/Poppler and macOS/CoreGraphics outputs are pixel-identical in general.

## Live GUI Writer typing in isolated Xvfb

[`tools/run_gui_probe.sh`](tools/run_gui_probe.sh) + [`tools/guest_gui_probe.sh`](tools/guest_gui_probe.sh) ran the **unmodified distro Writer GUI** inside the temporary VM on a private Xvfb `:99` display (1400×1000×24, Openbox). The blank ordinary ODT document already had `E1M1 Integrated Probe` at 512 pt selected in its paragraph style. `xdotool` sent individual key presses to the focused Writer window; no plugin, macro, or Writer setting was changed. The Writer profile was fresh at `file:///tmp/lo-gui-profile`; paste used only the disposable X11 clipboard inside Xvfb. No Mac GUI, Mac clipboard, or host keyboard was involved.

At each step the script saved the ODT (`Ctrl+S`), captured a root-window screenshot, copied the document text to the disposable guest clipboard (`Ctrl+A`, `Ctrl+C`, read with `xclip`, then collapsed the selection with `End`). After closing the GUI, the saved ODT snapshots were converted to PDF and rasterized at 72 dpi with the same Writer/Poppler tools for exact text/glyph/pixel verification. Evidence is in [`results/linux_libreoffice_writer_live_gui.json`](results/linux_libreoffice_writer_live_gui.json); text logs are in [`results/linux_writer_gui_*.txt` / `.log`](results/) and [`results/linux_writer_gui_run.log`](results/linux_writer_gui_run.log).

### Typed, Backspace, retype, and paste sequence

All 14 snapshots have the expected saved-ODT text, and every snapshot collected with clipboard capture has clipboard text equal to its ODT text:

| Step | Action | Saved ODT / clipboard text | PDF page raster (72 dpi) |
| --- | --- | --- | --- |
| `00-empty` | Initial blank styled document | `""` | blank page, 0 non-background px |
| `01-caret` | Type `^` | `^` | 131,072 px; viewport `(36,36)-(548,292)` |
| `02-w` | Type `w` | `^w` | 131,072 px; viewport `(36,36)-(548,292)` |
| `03-w-dot` | Type `.` | `^w.` | 131,072 px; viewport `(36,36)-(548,292)` |
| `04-w-dot-dot` | Type `.` | `^w..` | 131,072 px; viewport `(36,36)-(548,292)` |
| `05-backspace-one` | Backspace once | `^w.` | pixel-identical to `03-w-dot` |
| `06-backspace-two` | Backspace again | `^w` | pixel-identical to `02-w` |
| `07-cleared` | Backspace twice more | `""` | blank page, identical to `00-empty` |
| `08-retype-caret` | Fresh type `^` | `^` | pixel-identical to `01-caret` |
| `09-retype-w` | Type `w` | `^w` | pixel-identical to `02-w` |
| `10-retype-w-dot` | Type `.` | `^w.` | pixel-identical to `03-w-dot` |
| `11-retype-w-dot-dot` | Type `.` | `^w..` | pixel-identical to `04-w-dot-dot` |
| `12-empty-before-paste` | `Ctrl+A`, Backspace | `""` | blank page, identical to `00-empty` |
| `13-paste-w-dot-dot` | Paste `^w..` from disposable X11 clipboard | `^w..` | pixel-identical to `04-w-dot-dot` and `11-retype-w-dot-dot` |

Exact PDF-page raster pixel differences from the saved snapshots:

| Comparison | Differing pixels |
| --- | ---: |
| `01-caret` (`^`) vs `02-w` (`^w`) | 112 |
| `02-w` (`^w`) vs `03-w-dot` (`^w.`) | 944 |
| `03-w-dot` (`^w.`) vs `04-w-dot-dot` (`^w..`) | 528 |
| `01-caret` (`^`) vs `04-w-dot-dot` (`^w..`) | 1,568 |
| `05-backspace-one` vs `03-w-dot` | **0** |
| `06-backspace-two` vs `02-w` | **0** |
| `08`–`11` fresh retype vs `01`–`04` initially typed | **0 each** |
| `13-paste` vs `04` typed and `11` retyped | **0** |
| `07-cleared`, `12-empty-before-paste` vs `00-empty` | **0** |

Xvfb root-window screenshots (1400×1000) independently show the GUI state changes: 14 PNGs were captured. Exact wall-palette pixel counts in the screenshots were 0 for the three blank states and 58,806 (`^`), 58,850 (`^w`), 60,544 (`^w.`), 60,896 (`^w..`), matching across Backspace/retype/paste where expected. Whole-screenshot pixel differences were 2,584 for `^`→`^w`, 1,924 for `^w`→`^w.`, 1,180 for `^w.`→`^w..`, 5,486 for `^`→`^w..`, and **0** between typed `^w..` and pasted `^w..`. The screenshots are in `$VM_DIR/host_share/gui/screens/` only; the JSON records their SHA-256 hashes, palette counts, and difference counts.

For all non-empty GUI snapshots, the post-run headless PDF export also embedded both `E1M1IntegratedProbe` subsets (`Type 3` and `TrueType`) and preserved exact text (`pdftotext` returned `^`, `^w`, `^w.`, `^w..`); empty snapshots produced blank PDFs without embedded font glyphs. As in the batch run, `pdftotext` emitted ligature-name warnings on stderr (914 lines), while stdout text and rasterization succeeded.

### Caret/editing around the ligature glyphs

No editing failure around the ligature glyphs was observed in this test:

- Every individual key press changed the logical ODT/clipboard text by exactly one character and the viewport updated to the matching movement state.
- Backspace from the end removed one logical character at a time; `^w..` → `^w.` → `^w` reverted to pixel-identical earlier viewports, and further Backspaces returned to the blank page.
- Fresh retyping from the blank page and pasting `^w..` into a cleared paragraph reproduced the typed viewport pixel-for-pixel (PDF raster and GUI screenshot).

Limits of this caret/editing result: the test exercised end-of-document typing/deletion and whole-document selection/copy/paste only. It did not click inside the rendered viewport to place the caret between logical characters, delete from the middle, select a partial span, test undo/redo, or assert caret geometry/blink over the colored glyphs. Those remain untested and are the place to look first if editing around the ligature misbehaves.

All **15 live-GUI checks** pass: isolated Xvfb environment; all ODT texts; clipboard texts; typed-step viewport changes; Backspace restoration; cleared-document blankness; fresh-retype equality; paste equality; non-empty PDF font embedding; non-empty colored viewport geometry; 1400×1000 screenshots; viewport pixels present in screenshots; screenshot changes on typing; paste screenshot equality; headless conversion exit code 0.

## Scope: what the two tiers establish and do not establish

**Established here:**

- **Batch layout/PDF export:** unmodified distro Writer in Linux discovers the user-installed font, lays out ordinary FODT documents with default ligatures, and exports PDFs embedding the font with a state-dependent colored 32-column viewport; preserved text and rendered pixels are visible in Poppler outputs.
- **Live GUI typing (isolated Xvfb):** individual `^`, `w`, `.`, `.` keys, Backspace, fresh retyping, whole-document copy, and plain-text paste from a disposable guest clipboard all update the logical Writer document text and the rendered viewport consistently in unmodified Writer.
- **Host-key pinning:** the VM's SSH host key was pinned from the trusted virtiofs share and strictly verified before every command; a conflicting pin prevents any SSH connection.

**Not established here:**

- Caret geometry/blink over the colored glyphs, partial text selection, clicking inside the viewport to edit mid-string, undo/redo, IME, spellcheck, line wrapping, multiple paragraphs, styles, printing, or long/undo-heavy editing sessions were not tested.
- No other editor, distro, LibreOffice version, font backend, or desktop environment (Xfce/GNOME/Wayland) was tested.
- The bounded font contract is unchanged: up to four commands after `^`; a fifth character remains as a visible marker; invalid inputs, missing seed, reshaping across editor runs, and gameplay beyond the viewport are not solved.
- WAD-derived font/data redistribution has not been cleared. No font, PDF, PNG, screenshot, ODT, key, or WAD data is committed here; all such artifacts are in the temporary VM directory outside the repository.

## Reproducing locally

On this Mac, with an approved temporary directory and network access (commands are relative to the repository root; choose any temp path for `VM_DIR`):

```sh
cd editor_linux
python3 -m venv .venv
.venv/bin/python -m pip install -r requirements.txt

export VM_DIR=/path/inside/approved/temp/editor_linux_vm
.venv/bin/python tools/prepare_vm.py --work-dir "$VM_DIR"
```

`prepare_vm.py` downloads the pinned Ubuntu 24.04 arm64 cloud image (604,613,120 bytes; SHA-256 `988fa609ca9078ab9374d7574adb0c86ff108340a1afd24e1131018dcf9fb6c5`), converts its qcow2 clusters to a 20 GiB raw disk, creates a throw-away SSH identity and NoCloud seed ISO, compiles `vz_runner.swift`, and ad-hoc signs it with the Virtualization entitlement. Its cloud-init runcmd writes the guest's ed25519 SSH host public key and fingerprint into the host-owned virtiofs share before readiness. Start the headless VM from the temp directory:

```sh
cd "$VM_DIR"
nohup ./vz_runner --disk disk.raw --seed seed.iso --var-store efi.bin \
  --console console.log --share "$VM_DIR/host_share" --timeout 3600 \
  > runner.log 2>&1 &
# Wait for host_share/cloud-init-ready, host_share/ssh_host_ed25519_key.pub,
# and host_share/ssh_host_ed25519_key.fingerprint. Cloud-init installs
# LibreOffice Writer, Poppler, Xvfb/xdotool/xclip/ImageMagick/Openbox and
# configures the VM's default ubuntu user.
```

Pin the host key from the trusted virtiofs share before any SSH call. This writes `$VM_DIR/known_hosts` if absent, verifies it if present, confirms it with `ssh-keygen -F`, compares the guest fingerprint file, and refuses a conflicting pin:

```sh
cd editor_linux
.venv/bin/python tools/pin_host_key.py \
  --share "$VM_DIR/host_share" --host 192.168.64.2 \
  --known-hosts "$VM_DIR/known_hosts"
```

Both runners call `pin_host_key.py` again before each run and connect only with strict checking against that pinned file; they do not accept or use an unpinned host key. Then from the repo root:

```sh
# Batch Writer layout/PDF export (13 checks):
VM_DIR="$VM_DIR" editor_linux/tools/run_probe.sh

# Live GUI Writer in isolated Xvfb (15 checks); relies on the same pinned VM.
# Fresh VMs from prepare_vm.py already have the GUI test packages. The existing
# temp VM in this run had them installed once through the strict SSH connection:
#   sudo apt-get install -y xvfb xdotool xclip x11-utils imagemagick openbox dbus-x11 x11-apps
VM_DIR="$VM_DIR" editor_linux/tools/run_gui_probe.sh
```

Expected endings of both runs:

```text
# run_probe.sh
wrote editor_linux/results/linux_libreoffice_writer.json
  PASS soffice_exit_zero
  PASS all_documents_converted_as_writer
  PASS font_visible_to_fontconfig
  PASS fontconfig_match_is_e1m1
  PASS all_pdfs_have_correct_page
  PASS all_pdfs_created_by_writer
  PASS all_pdfs_embed_font
  PASS text_recovers_original_input
  PASS every_png_viewport_height_256
  PASS every_png_viewport_at_least_512_wide
  PASS w_differs_from_w_dot_dot
  PASS spawn_differs_from_w
  PASS fifth_tick_differs_from_www
all_checks_pass=True

# run_gui_probe.sh
wrote editor_linux/results/linux_libreoffice_writer_live_gui.json
  PASS gui_environment_isolated_xvfb
  PASS all_expected_odt_texts_match
  PASS clipboard_texts_match_saved_odt
  PASS typed_characters_change_viewport
  PASS backspace_restores_previous_viewport
  PASS cleared_document_is_blank
  PASS fresh_retyping_matches_typed_viewport
  PASS paste_matches_typed_viewport
  PASS nonempty_snapshots_embed_font_in_pdf
  PASS nonempty_snapshots_render_colored_viewport
  PASS gui_screenshots_captured_1400x1000
  PASS gui_screenshots_show_viewport_for_nonempty
  PASS gui_screenshots_change_when_typing
  PASS gui_screenshot_paste_matches_typed
  PASS headless_conversion_exit_zero
all_checks_pass=True
```

Shut the VM down using the pinned host key and strict checking (no `StrictHostKeyChecking=no`):

```sh
ssh -F /dev/null -i "$VM_DIR/id_ed25519" \
  -o IdentitiesOnly=yes -o BatchMode=yes \
  -o StrictHostKeyChecking=yes -o UserKnownHostsFile="$VM_DIR/known_hosts" \
  -o GlobalKnownHostsFile=/dev/null -o UpdateHostKeys=no \
  -o HostKeyAlgorithms=ssh-ed25519 -o PubkeyAcceptedAlgorithms=ssh-ed25519 \
  -o ControlMaster=no -o ControlPath=none \
  ubuntu@192.168.64.2 'sudo poweroff'
```

The VM used here was shut down cleanly (`vz_runner: guest stopped`). Temporary PDFs, PNGs, screenshots, ODT snapshots, VM image/disk, and keys remain only under `$VM_DIR` for inspection and are not tracked. Nothing outside `editor_linux/` and that temporary directory was written.

### Smallest reproducible manual Linux setup (no Mac VM helper)

On any ordinary Ubuntu 24.04 arm64 Linux machine or VM with a desktop/terminal (no cloud-init automation needed):

```sh
# 1. Distro editor and PDF tools; no custom build or editor modifications.
sudo apt-get update
sudo apt-get install -y libreoffice-writer poppler-utils fontconfig python3

# 2. Build the existing font on a machine that has the repo/WAD, or copy in the
#    already-generated temp font (never upload it to a third-party service):
#    PYTHONDONTWRITEBYTECODE=1 editor_linux/.venv/bin/python \
#      view_font/integrated.py e1m1-integrated.ttf
mkdir -p ~/.local/share/fonts
cp e1m1-integrated.ttf ~/.local/share/fonts/
fc-cache -f ~/.local/share/fonts
fc-match 'E1M1 Integrated Probe'

# 3. Generate ordinary FODT documents and convert them with Writer headless.
python3 tools/make_documents.py --output-dir docs
mkdir -p out
soffice --headless --norestore -env:UserInstallation=file:///tmp/lo-profile-e1m1 \
  --convert-to pdf --outdir out docs/*.fodt

# 4. Inspect/PDF rasterize. (Then copy out/ back and run analyze_outputs.py.)
pdffonts out/w.pdf
pdftotext out/w.pdf -
pdftoppm -png -r 72 -singlefile out/w.pdf out/w
```

For a manual GUI check on such a machine, install `libreoffice` with a desktop, copy the font to `~/.local/share/fonts`, refresh fontconfig, open a new Writer document, choose `E1M1 Integrated Probe` at 512 pt, type `^`, `w`, `.`, `.` individually (with default ligatures), Backspace, and paste. The automated live GUI run above did this inside an isolated Xvfb session with a disposable guest clipboard; it did not use the Mac GUI.

## Files

```text
editor_linux/
  .gitignore
  LICENSE                       MIT, Copyright (c) 2026 Scott Ratchford
  README.md                     this report
  requirements.txt              fonttools==4.60.1, uharfbuzz==0.52.0, pillow==13.0.0, pycdlib==1.14.0
  results/
    font-build.log                            font build statistics for the batch run
    linux_environment.txt                     batch guest OS/package/fontconfig facts
    linux_libreoffice_writer.json             batch evidence report (13 checks)
    pdf_report.txt                            batch pdfinfo/pdffonts/pdftotext/pdftoppm stdout
    soffice-convert.log                       batch Writer conversion log
    linux_writer_gui_environment.txt          live GUI guest package/session facts
    linux_writer_gui_run.log                  live GUI window/profile/step log
    linux_writer_gui_pdf_report.txt           GUI snapshot PDF/raster inspection stdout
    linux_writer_gui_pdf_convert.log          GUI snapshot headless conversion log
    linux_libreoffice_writer_live_gui.json    live GUI evidence report (15 checks)
  tools/
    analyze_outputs.py          batch PDF/PNG log analysis and evidence JSON writer
    analyze_gui_outputs.py      live GUI ODT/PDF/PNG/screenshot analysis and JSON writer
    guest_probe.sh              runs inside the VM over SSH; batch font + Writer
    guest_gui_probe.sh          runs inside the VM over SSH; isolated Xvfb GUI typing
    make_documents.py           generates FODT test documents and the blank GUI fixture
    pin_host_key.py             validates guest host key from virtiofs and pins known_hosts
    prepare_vm.py               pinned Ubuntu image -> raw disk + cloud-init seed + signed VZ runner
    run_probe.sh                pinned-SSH host orchestrator for batch Writer PDF evidence
    run_gui_probe.sh            pinned-SSH host orchestrator for live Xvfb GUI evidence
    vz_runner.swift             headless Apple Virtualization.framework runner
```

Source/text only in the repository; no `.ttf`, PDF, PNG, screenshot, ODT, WAD, VM image, key, tool binary, or GitHub Actions workflow is present under `editor_linux/`. Temporary artifacts are under `$VM_DIR` and are not tracked.

## License and provenance

Independent code and documentation in `editor_linux/` are MIT licensed, Copyright © 2026 Scott Ratchford; see [`LICENSE`](LICENSE). `view_font/` and `motion_font/` are independent MIT work by Scott Ratchford with upstream id Software GPLv2 attribution for movement/fine-angle data as documented there; the WAD is separate game data and is not redistributed or relicensed here. `editor_linux/` only reads/builds the existing font and does not modify those directories or `oracle/`.
