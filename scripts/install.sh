#!/bin/sh
# Extract one verified release into a new directory. No sudo, PATH or service changes.
set -eu

install_decision_mcp() {
    version=0.4.0
    release="https://github.com/Mentioum/decision-mcp/releases/download/v$version"
    dest="decision-mcp-$version"
    case "$(uname -s)-$(uname -m)" in
        Linux-x86_64) platform=linux-x86_64 ;;
        Linux-aarch64|Linux-arm64) platform=linux-arm64 ;;
        Darwin-arm64) platform=macos-arm64 ;;
        Darwin-x86_64)
            if [ "$(sysctl -n hw.optional.arm64 2>/dev/null || true)" != 1 ]; then
                echo "The macOS download requires Apple Silicon." >&2
                exit 1
            fi
            platform=macos-arm64 ;;
        *) echo "No Decision MCP download for $(uname -sm)." >&2; exit 1 ;;
    esac
    if [ -e "$dest" ] || [ -L "$dest" ]; then
        echo "$dest already exists. Start it from there or install in a new directory." >&2
        exit 1
    fi

    stage=$(mktemp -d ./.decision-mcp.XXXXXXXX)
    trap 'rm -rf "$stage"' EXIT
    name="decision-mcp-$platform"
    file="$name.tar.gz"
    echo "Downloading Decision MCP $version for $platform"
    curl -fsSL --retry 3 "$release/SHA256SUMS" -o "$stage/SHA256SUMS"
    curl -fsSL --retry 3 "$release/$file" -o "$stage/$file"
    expected=$(awk -v file="$file" '$2 == file { print $1 }' "$stage/SHA256SUMS")
    if command -v sha256sum >/dev/null; then
        hash=$(sha256sum "$stage/$file")
    else
        hash=$(shasum -a 256 "$stage/$file")
    fi
    if [ "${hash%% *}" != "$expected" ]; then
        echo "SHA-256 verification failed for $file" >&2
        exit 1
    fi

    tar -xzf "$stage/$file" -C "$stage"
    test -x "$stage/$name/decision-mcp"
    test -f "$stage/$name/examples/support-v1.json"
    mv "$stage/$name" "$dest"
    echo "Installed in ./$dest"
    echo "cd $dest && ./decision-mcp --rubrics examples"
}

install_decision_mcp
