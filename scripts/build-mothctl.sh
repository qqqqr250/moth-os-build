#!/bin/bash
# Build the static `mothctl` control-center binary for both architectures.
#
# `mothctl` is a std-only Rust program with no external crates, linked
# statically against musl so it runs on bookworm and on old i386 machines
# without depending on the host's glibc. Both builds are shipped in
# moth-base and selected at run time by /usr/bin/mothctl, the same way fetch
# works (keeps moth-base Architecture: all).
#
# Requires a Rust toolchain with the musl targets:
#   rustup target add x86_64-unknown-linux-musl i686-unknown-linux-musl
# scripts/setup-host.sh installs these under /usr/local/cargo.
#
# Usage: ./scripts/build-mothctl.sh [OUTPUT_DIR]
set -euo pipefail

ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
SRC="$ROOT/tools/mothctl"
BINOUT="${1:-${BINOUT:-$ROOT/.cache/mothctl-tool}}"
VERSION="${MOTH_VERSION:-${VERSION:-13.0.0}}"

# Make a rustup installed under /usr/local (setup-host.sh) or in the invoking
# user's home visible even when the script runs through sudo.
if [ -z "${RUSTUP_HOME:-}" ] && [ -d /usr/local/rustup ]; then
    export RUSTUP_HOME=/usr/local/rustup
fi
if [ -z "${CARGO_HOME:-}" ] && [ -d /usr/local/cargo ]; then
    export CARGO_HOME=/usr/local/cargo
fi
export PATH="/usr/local/cargo/bin:${HOME:-/root}/.cargo/bin:/root/.cargo/bin:$PATH"

if ! command -v cargo >/dev/null 2>&1; then
    echo "ERROR: cargo not found. Run ./scripts/setup-host.sh (or install rustup)." >&2
    exit 1
fi

for target in x86_64-unknown-linux-musl i686-unknown-linux-musl; do
    if command -v rustup >/dev/null 2>&1; then
        if ! rustup target list --installed 2>/dev/null | grep -qx "$target"; then
            echo "==> adding Rust target $target"
            rustup target add "$target"
        fi
    fi
done

# rust-lld is bundled with rustc and cross-links musl binaries without needing
# musl-gcc or a cross C toolchain. Setting these per target keeps the build
# self-contained even when the host has no gcc-multilib.
link_and_flags() {
    local target="$1"
    local upper
    upper="$(echo "$target" | tr 'a-z-' 'A-Z_')"
    export "CARGO_TARGET_${upper}_LINKER=rust-lld"
    export "CARGO_TARGET_${upper}_RUSTFLAGS=-C link-self-contained=yes"
}
link_and_flags x86_64-unknown-linux-musl
link_and_flags i686-unknown-linux-musl

mkdir -p "$BINOUT"
export CARGO_TARGET_DIR="$SRC/target"
export MOTH_VERSION="$VERSION"

echo "==> building mothctl $VERSION (amd64)"
cargo build --release --manifest-path "$SRC/Cargo.toml" \
    --target x86_64-unknown-linux-musl
echo "==> building mothctl $VERSION (i386)"
cargo build --release --manifest-path "$SRC/Cargo.toml" \
    --target i686-unknown-linux-musl

install -m 0755 "$CARGO_TARGET_DIR/x86_64-unknown-linux-musl/release/mothctl" \
    "$BINOUT/mothctl-amd64"
install -m 0755 "$CARGO_TARGET_DIR/i686-unknown-linux-musl/release/mothctl" \
    "$BINOUT/mothctl-i386"

# Sanity check that the results really are static (no interpreter needed).
for arch in amd64 i386; do
    bin="$BINOUT/mothctl-$arch"
    if command -v file >/dev/null 2>&1; then
        file "$bin" | grep -Eq 'statically linked|static-pie linked' || {
            echo "ERROR: $bin is not statically linked" >&2
            file "$bin" >&2
            exit 1
        }
    fi
done

# On an x86_64 host the i386 static binary can run directly; smoke-test both
# when the host matches the build target.
if [ "$(uname -m)" = x86_64 ] && [ "$(uname -s)" = Linux ]; then
    "$BINOUT/mothctl-amd64" version >/dev/null
    "$BINOUT/mothctl-i386" version >/dev/null
fi

echo "built $BINOUT/mothctl-amd64"
echo "built $BINOUT/mothctl-i386"
