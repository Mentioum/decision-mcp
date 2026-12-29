#!/bin/sh
# Assemble the public archive from an explicit list. Keep local config and
# additional rubrics out even if present in the checkout.
set -eu
umask 022
cd "$(dirname "$0")/.."
if [ "$(uname -sm)" != "Linux x86_64" ]; then
    echo "Run this packaging script on x86-64 Linux." >&2
    exit 1
fi
name=decision-mcp-linux-x86_64
toolchain=${BLOOD_TOOLCHAIN_DIR:-"$HOME/.blood/toolchains/v0.0.26"}
mkdir -p build dist
stage=$(mktemp -d "$PWD/build/package.XXXXXXXX")
trap 'rm -rf "$stage"' EXIT
dest="$stage/$name"
mkdir -p "$dest/docs" "$dest/examples" "$dest/licenses/blood"
blood build --frozen --release decision.main -o "$dest/decision-mcp"
install -m 644 LICENSE README.md INSTALL.md "$dest/"
install -m 644 docs/banner.png docs/reference.md "$dest/docs/"
install -m 644 examples/support-v1.json examples/decision-mcp.service "$dest/examples/"
install -m 644 "$toolchain/LICENSE" "$toolchain/THIRD-PARTY-NOTICES.md" \
    "$toolchain/UNICODE-LICENSE.txt" "$dest/licenses/blood/"
tar --sort=name --mtime="@${SOURCE_DATE_EPOCH:-0}" --owner=0 --group=0 --numeric-owner \
    -C "$stage" -czf "dist/$name.tar.gz" "$name"
cd dist
sha256sum "$name.tar.gz" > SHA256SUMS
sha256sum -c SHA256SUMS
