#!/usr/bin/env bash
# Build the pinned Graphite probe toolchain entirely inside a caller-supplied
# temporary directory. No package manager, global install, /usr/local write,
# or system library replacement is performed.
#
# Usage:
#   tools/bootstrap_toolchain.sh /path/in/approved/temp/graphite_toolchain
# or:
#   GRAPHITE_TOOLCHAIN=/path/in/approved/temp/graphite_toolchain tools/bootstrap_toolchain.sh
#
# Pinned inputs (network access required):
#   cmake 3.31.6 (pip wheel in a toolchain-local venv)
#   ICU 78.1 sources (GitHub release tarball, SHA-256 checked)
#   grcompiler v5.2.1  https://github.com/silnrsi/grcompiler
#   graphite2 1.3.15   https://github.com/silnrsi/graphite
#   HarfBuzz 12.1.0    https://github.com/harfbuzz/harfbuzz
#
# Resulting paths are resolved by tickprobe.toolchain.Toolchain:
#   $TOOLCHAIN/grcompiler/bin/{grcompiler,gdlpp}
#   $TOOLCHAIN/grcompiler/share/grcompiler/stddef.gdh
#   $TOOLCHAIN/graphite2-build/gr2fonttest/gr2fonttest
#   $TOOLCHAIN/hb_pick
#   $TOOLCHAIN/icu/lib
set -euo pipefail

TOOLCHAIN="${GRAPHITE_TOOLCHAIN:-${1:-}}"
if [ -z "$TOOLCHAIN" ]; then
  echo "usage: GRAPHITE_TOOLCHAIN=/approved/temp/dir $0" >&2
  exit 2
fi
mkdir -p "$TOOLCHAIN"
TOOLCHAIN="$(cd "$TOOLCHAIN" && pwd)"
TOOLS_DIR="$(cd "$(dirname "$0")" && pwd)"

PYTHON="${PYTHON:-python3}"
JOBS="${JOBS:-$(sysctl -n hw.ncpu 2>/dev/null || nproc 2>/dev/null || echo 4)}"
mkdir -p "$TOOLCHAIN"/{src,build,logs}

CMAKE_VERSION="3.31.6"
ICU_VERSION="78.1"
ICU_URL="https://github.com/unicode-org/icu/releases/download/release-${ICU_VERSION}/icu4c-${ICU_VERSION}-sources.tgz"
ICU_SHA256="6217f58ca39b23127605cfc6c7e0d3475fe4b0d63157011383d716cb41617886"
GRCOMPILER_TAG="v5.2.1"
GRAPHITE2_TAG="1.3.15"
HARFBUZZ_TAG="12.1.0"

echo "==> toolchain directory: $TOOLCHAIN"

# 1. cmake in a toolchain-local venv (no global install).
if [ ! -x "$TOOLCHAIN/venv/bin/cmake" ]; then
  echo "==> creating toolchain-local venv with cmake==$CMAKE_VERSION"
  "$PYTHON" -m venv "$TOOLCHAIN/venv"
  "$TOOLCHAIN/venv/bin/pip" install --disable-pip-version-check "cmake==$CMAKE_VERSION" \
    >"$TOOLCHAIN/logs/pip-cmake.log" 2>&1
fi
CMAKE="$TOOLCHAIN/venv/bin/cmake"

# 2. ICU from source, installed under the temporary toolchain.
if [ ! -e "$TOOLCHAIN/icu/lib/libicuuc.dylib" ] && [ ! -e "$TOOLCHAIN/icu/lib/libicuuc.so" ]; then
  echo "==> building ICU $ICU_VERSION from source"
  ICU_TGZ="$TOOLCHAIN/src/icu4c-${ICU_VERSION}-sources.tgz"
  if [ ! -f "$ICU_TGZ" ]; then
    curl -fsSL "$ICU_URL" -o "$ICU_TGZ"
  fi
  ACTUAL_SHA="$("$PYTHON" -c 'import hashlib,sys; print(hashlib.sha256(open(sys.argv[1],"rb").read()).hexdigest())' "$ICU_TGZ")"
  if [ "$ACTUAL_SHA" != "$ICU_SHA256" ]; then
    echo "ICU source SHA-256 mismatch: $ACTUAL_SHA" >&2
    exit 1
  fi
  tar -xzf "$ICU_TGZ" -C "$TOOLCHAIN/src"
  mkdir -p "$TOOLCHAIN/build/icu"
  (
    cd "$TOOLCHAIN/build/icu"
    "$TOOLCHAIN/src/icu/source/configure" \
      --prefix="$TOOLCHAIN/icu" \
      --disable-samples --disable-tests --disable-extras \
      --disable-icuio --disable-layoutex --disable-dyload
    make -j"$JOBS"
    make install
  ) >"$TOOLCHAIN/logs/icu-build.log" 2>&1
  echo "    ICU installed at $TOOLCHAIN/icu"
else
  echo "==> ICU already built"
fi

clone_tag() {
  local repo="$1" dir="$2" tag="$3"
  if [ ! -d "$dir/.git" ]; then
    echo "==> cloning $repo @ $tag"
    git clone --quiet --depth 1 --branch "$tag" "$repo" "$dir"
  else
    echo "==> source already present: $dir"
  fi
}

# 3. grcompiler v5.2.1.
clone_tag https://github.com/silnrsi/grcompiler.git "$TOOLCHAIN/src/grcompiler" "$GRCOMPILER_TAG"
if [ ! -x "$TOOLCHAIN/grcompiler/bin/grcompiler" ]; then
  echo "==> building grcompiler $GRCOMPILER_TAG"
  # grcompiler 5.2.1 calls FetchContent_Declare(icu URL ${ICU_URL}) even when
  # using a system/local ICU; newer CMake rejects the empty URL. Guard it.
  "$PYTHON" - "$TOOLCHAIN/src/grcompiler/compiler/CMakeLists.txt" <<'PY'
import sys
from pathlib import Path
path = Path(sys.argv[1])
text = path.read_text()
old = "FetchContent_Declare(icu URL ${ICU_URL})\n"
if old in text:
    text = text.replace(
        old,
        "if (DEFINED ICU_URL)\n    FetchContent_Declare(icu URL ${ICU_URL})\nendif()\n",
    )
    path.write_text(text)
PY
  "$CMAKE" -S "$TOOLCHAIN/src/grcompiler" -B "$TOOLCHAIN/build/grcompiler" \
    -DCMAKE_BUILD_TYPE=Release \
    -DCMAKE_PREFIX_PATH="$TOOLCHAIN/icu" \
    -DICU_ROOT="$TOOLCHAIN/icu" \
    -DCMAKE_INSTALL_PREFIX="$TOOLCHAIN/grcompiler" \
    >"$TOOLCHAIN/logs/grcompiler-configure.log" 2>&1
  "$CMAKE" --build "$TOOLCHAIN/build/grcompiler" --parallel "$JOBS" \
    >"$TOOLCHAIN/logs/grcompiler-build.log" 2>&1
  "$CMAKE" --install "$TOOLCHAIN/build/grcompiler" \
    >"$TOOLCHAIN/logs/grcompiler-install.log" 2>&1
else
  echo "==> grcompiler already built"
fi

# 4. graphite2 1.3.15 (static library plus gr2fonttest).
clone_tag https://github.com/silnrsi/graphite.git "$TOOLCHAIN/src/graphite2" "$GRAPHITE2_TAG"
if [ ! -x "$TOOLCHAIN/graphite2-build/gr2fonttest/gr2fonttest" ]; then
  echo "==> building graphite2 $GRAPHITE2_TAG"
  "$CMAKE" -S "$TOOLCHAIN/src/graphite2" -B "$TOOLCHAIN/graphite2-build" \
    -DCMAKE_BUILD_TYPE=Release \
    -DBUILD_SHARED_LIBS=OFF \
    -DBUILD_TESTING=OFF \
    >"$TOOLCHAIN/logs/graphite2-configure.log" 2>&1
  "$CMAKE" --build "$TOOLCHAIN/graphite2-build" --parallel "$JOBS" \
    >"$TOOLCHAIN/logs/graphite2-build.log" 2>&1
else
  echo "==> graphite2 already built"
fi

# 5. HarfBuzz 12.1.0 static library with the complementary Graphite2 shaper.
clone_tag https://github.com/harfbuzz/harfbuzz.git "$TOOLCHAIN/src/harfbuzz" "$HARFBUZZ_TAG"
if [ ! -f "$TOOLCHAIN/harfbuzz-build/libharfbuzz.a" ]; then
  echo "==> building HarfBuzz $HARFBUZZ_TAG with Graphite2 shaper"
  "$CMAKE" -S "$TOOLCHAIN/src/harfbuzz" -B "$TOOLCHAIN/harfbuzz-build" \
    -DCMAKE_BUILD_TYPE=Release \
    -DBUILD_SHARED_LIBS=OFF \
    -DHB_HAVE_GRAPHITE2=ON \
    -DHB_BUILD_UTILS=OFF \
    -DHB_BUILD_SUBSET=OFF \
    -DHB_HAVE_CORETEXT=OFF \
    -DHB_HAVE_FREETYPE=OFF \
    -DHB_HAVE_GLIB=OFF \
    -DHB_HAVE_ICU=OFF \
    -DGRAPHITE2_INCLUDE_DIR="$TOOLCHAIN/src/graphite2/include" \
    -DGRAPHITE2_LIBRARY="$TOOLCHAIN/graphite2-build/src/libgraphite2.a" \
    >"$TOOLCHAIN/logs/harfbuzz-configure.log" 2>&1
  "$CMAKE" --build "$TOOLCHAIN/harfbuzz-build" --parallel "$JOBS" \
    >"$TOOLCHAIN/logs/harfbuzz-build.log" 2>&1
else
  echo "==> HarfBuzz already built"
fi

# 6. hb_pick helper linked against the Graphite2-enabled HarfBuzz.
echo "==> compiling hb_pick"
CXXLIB="-lc++"
if [ "$(uname -s)" != "Darwin" ]; then
  CXXLIB="-lstdc++ -lpthread"
fi
${CC:-cc} -O2 \
  -I"$TOOLCHAIN/src/harfbuzz/src" \
  -I"$TOOLCHAIN/src/graphite2/include" \
  "$TOOLS_DIR/hb_pick.c" \
  "$TOOLCHAIN/harfbuzz-build/libharfbuzz.a" \
  "$TOOLCHAIN/graphite2-build/src/libgraphite2.a" \
  $CXXLIB -lm \
  -o "$TOOLCHAIN/hb_pick"

# 7. Environment helper for interactive use.
cat >"$TOOLCHAIN/env.sh" <<EOF
# Generated by graphite_probe/tools/bootstrap_toolchain.sh
export GRAPHITE_TOOLCHAIN="$TOOLCHAIN"
export GRAPHITE_GRCOMPILER="$TOOLCHAIN/grcompiler/bin/grcompiler"
export GRAPHITE_GDLPP="$TOOLCHAIN/grcompiler/bin/gdlpp"
export GRAPHITE_STDDEF_DIR="$TOOLCHAIN/grcompiler/share/grcompiler"
export GRAPHITE_GR2FONTTEST="$TOOLCHAIN/graphite2-build/gr2fonttest/gr2fonttest"
export GRAPHITE_HB_PICK="$TOOLCHAIN/hb_pick"
export PATH="$TOOLCHAIN/grcompiler/bin:\$PATH"
export GDLPP="$TOOLCHAIN/grcompiler/bin/gdlpp"
export GDLPP_PREFS="-I$TOOLCHAIN/grcompiler/share/grcompiler"
export DYLD_LIBRARY_PATH="$TOOLCHAIN/icu/lib\${DYLD_LIBRARY_PATH:+:\$DYLD_LIBRARY_PATH}"
export LD_LIBRARY_PATH="$TOOLCHAIN/icu/lib\${LD_LIBRARY_PATH:+:\$LD_LIBRARY_PATH}"
EOF

echo "==> done"
DYLD_LIBRARY_PATH="$TOOLCHAIN/icu/lib" LD_LIBRARY_PATH="$TOOLCHAIN/icu/lib" \
  "$TOOLCHAIN/grcompiler/bin/grcompiler" -h 2>&1 | head -2 || true
"$TOOLCHAIN/hb_pick" --list-shapers
echo "source $TOOLCHAIN/env.sh"
