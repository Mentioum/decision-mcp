#!/bin/sh
# Build a native release. Only explicitly listed files may enter the archive.
set -eu
umask 022
cd "$(dirname "$0")/.."
exe=decision-mcp
case "$(uname -s)-$(uname -m)" in
    Linux-x86_64) platform=linux-x86_64 ;;
    Linux-aarch64|Linux-arm64) platform=linux-arm64 ;;
    Darwin-arm64) platform=macos-arm64 ;;
    MINGW*-x86_64|MSYS*-x86_64) platform=windows-x86_64; exe=decision-mcp.exe ;;
    *) echo "Unsupported release host: $(uname -sm)" >&2; exit 1 ;;
esac
name="decision-mcp-$platform"
toolchain=${BLOOD_TOOLCHAIN_DIR:-"$HOME/.blood/toolchains/v0.0.26"}
mkdir -p build dist
stage=$(mktemp -d "$PWD/build/package.XXXXXXXX")
trap 'rm -rf "$stage"' EXIT
dest="$stage/$name"
mkdir -p "$dest/docs" "$dest/examples" "$dest/licenses/blood"
# The model runs out of process. Keep the gateway usable on older CPUs.
BLOOD_CPU=generic blood build --frozen --release decision.main -o "$dest/$exe"
install -m 644 LICENSE README.md INSTALL.md CHANGELOG.md "$dest/"
install -m 644 docs/banner.png docs/rubric-to-tool.png docs/reference.md "$dest/docs/"
install -m 644 examples/support-v1.json examples/decision-mcp.service "$dest/examples/"
install -m 644 "$toolchain/LICENSE" "$toolchain/THIRD-PARTY-NOTICES.md" \
    "$toolchain/UNICODE-LICENSE.txt" "$dest/licenses/blood/"

archive=$name.tar.gz
case "$platform" in
    linux-*)
        tar --sort=name --mtime="@${SOURCE_DATE_EPOCH:-0}" --owner=0 --group=0 --numeric-owner \
            -C "$stage" -czf "$stage/$archive" "$name" ;;
    macos-*)
        codesign --verify "$dest/$exe"
        COPYFILE_DISABLE=1 tar -C "$stage" -czf "$stage/$archive" "$name" ;;
    windows-*)
        archive=$name.zip
        (cd "$stage" && 7z a -tzip "$archive" "$name") ;;
esac
mv "$stage/$archive" dist/
cd dist
if command -v sha256sum >/dev/null; then
    # Git Bash defaults to a '*' binary marker. Match the Linux release manifest.
    checksum=$(sha256sum "$archive")
    printf '%s  %s\n' "${checksum%% *}" "$archive" > SHA256SUMS
    sha256sum -c SHA256SUMS
else
    shasum -a 256 "$archive" > SHA256SUMS
    shasum -a 256 -c SHA256SUMS
fi
