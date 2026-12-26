#!/bin/bash
# Install the host packages needed to build and test MOTH OS.
set -euo pipefail

if [ "$(id -u)" -ne 0 ]; then
    exec sudo -- "$0" "$@"
fi

dpkg --add-architecture i386
apt-get update
apt-get install -y --no-install-recommends \
    live-build debootstrap squashfs-tools \
    xorriso genisoimage isolinux syslinux-utils syslinux-common \
    grub-pc-bin grub-efi-amd64-bin mtools dosfstools parted e2fsprogs \
    qemu-system-x86 ovmf sbsigntool zstd xz-utils curl ca-certificates rsync whiptail \
    debian-archive-keyring build-essential binutils gnupg

# The static `mothctl` control-center binary is cross-built for amd64 and i386
# with Rust + musl. Bookworm's packaged rustc is too old for the code, so use
# rustup installed under /usr/local (seed below). python3 is needed by the
# build's deshell tests.
if ! command -v rustup >/dev/null 2>&1; then
    export RUSTUP_HOME="${RUSTUP_HOME:-/usr/local/rustup}"
    export CARGO_HOME="${CARGO_HOME:-/usr/local/cargo}"
    curl --proto '=https' --tlsv1.2 -sSf https://sh.rustup.rs |
        sh -s -- -y --profile minimal --default-toolchain stable --no-modify-path
fi
if [ -d /usr/local/cargo/bin ]; then
    export PATH="/usr/local/cargo/bin:$PATH"
fi
if command -v rustup >/dev/null 2>&1; then
    rustup target add x86_64-unknown-linux-musl i686-unknown-linux-musl
else
    echo "WARNING: rustup is not available; scripts/build-mothctl.sh will need it." >&2
fi

echo
echo "live-build version:"
lb --version || true
