#!/bin/sh
set -eu

script_dir=$(CDPATH= cd -- "$(dirname -- "$0")" && pwd)
temp_dir=$(mktemp -d "${TMPDIR:-/tmp}/clipboard-test.XXXXXXXX")
trap 'rm -rf "$temp_dir"' EXIT HUP INT TERM

mkdir "$temp_dir/bin" "$temp_dir/work"
cat > "$temp_dir/bin/pbpaste" <<'EOF'
#!/bin/sh
cat "$CLIPBOARD_FIXTURE"
EOF
chmod +x "$temp_dir/bin/pbpaste"
PATH="$temp_dir/bin:$PATH"
CLIPBOARD_FIXTURE="$temp_dir/fixture"
export PATH CLIPBOARD_FIXTURE

cd "$temp_dir/work"

# Include multiple lines, a blank line, and no final newline.
printf 'first line\n\nthird line without newline' > "$CLIPBOARD_FIXTURE"
sh "$script_dir/save-clipboard.sh"
cmp "$CLIPBOARD_FIXTURE" new-file.txt

# A shorter value must replace, not append to, the existing file.
printf 'replacement\n' > "$CLIPBOARD_FIXTURE"
sh "$script_dir/save-clipboard.sh"
cmp "$CLIPBOARD_FIXTURE" new-file.txt

# Empty clipboard text must truncate the existing file.
: > "$CLIPBOARD_FIXTURE"
sh "$script_dir/save-clipboard.sh"
cmp "$CLIPBOARD_FIXTURE" new-file.txt

printf 'All clipboard save tests passed.\n'
