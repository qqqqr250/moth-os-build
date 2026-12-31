#!/bin/bash
# Boot a MOTH OS ISO or disk image in QEMU.
#
# Usage: ./scripts/test-qemu.sh [i386|amd64|amd64-tv] [RAM_MB] [OPTION...]
# Options:
#   --persistence   attach a 512M ext4 persistence disk (live ISO)
#   --uefi          boot with UEFI firmware (OVMF, Secure Boot off)
#   --secureboot    boot with UEFI firmware and Secure Boot enabled (OVMF,
#                   Microsoft keys enrolled in the NVRAM template)
#   --disk          boot the raw disk image (out/moth-13-<arch>.img.zst)
#                   instead of the ISO
# Environment:
#   SERIAL=1        no display, serial console on stdio
#   SERIAL_SOCK=... no display, serial console on a unix socket (scripted tests)
#   QEMU_TIMEOUT=.. stop QEMU after N seconds (uses timeout(1); exit 124)
#   OVMF_CODE=...   override the OVMF code firmware file
#   OVMF_VARS=...   override the OVMF NVRAM template
#
# UEFI and Secure Boot tests need the amd64 edition; i386 is BIOS-only.
set -euo pipefail

ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"

ARCH="i386"
RAM="256"
if [ "$#" -gt 0 ]; then
    ARCH="$1"
    shift
fi
if [ "$#" -gt 0 ] && [[ "$1" =~ ^[0-9]+$ ]]; then
    RAM="$1"
    shift
fi

PERSISTENCE=0
UEFI=0
SECUREBOOT=0
BOOT_DISK=0
while [ "$#" -gt 0 ]; do
    case "$1" in
        --persistence) PERSISTENCE=1 ;;
        --uefi)        UEFI=1 ;;
        --secureboot)  UEFI=1; SECUREBOOT=1 ;;
        --disk)        BOOT_DISK=1 ;;
        *)
            echo "usage: $0 [i386|amd64|amd64-tv] [RAM_MB] [--persistence] [--uefi] [--secureboot] [--disk]" >&2
            exit 1
            ;;
    esac
    shift
done

TARGET="$ARCH"
case "$ARCH" in
    i386)     QEMU="qemu-system-i386";  CPU="pentium3"; ISO_NAME="moth-13-i386-desktop.iso" ;;
    amd64)    QEMU="qemu-system-x86_64"; CPU="core2duo"; ISO_NAME="moth-13-amd64-desktop.iso" ;;
    amd64-tv) QEMU="qemu-system-x86_64"; CPU="core2duo"; ISO_NAME="moth-13-amd64-tv.iso"; ARCH="amd64" ;;
    *)
        echo "usage: $0 [i386|amd64|amd64-tv] [RAM_MB] [OPTIONS]" >&2
        exit 1
        ;;
esac

command -v "$QEMU" >/dev/null 2>&1 || {
    echo "ERROR: $QEMU not found. Run ./scripts/setup-host.sh first." >&2
    exit 1
}

if [ "$UEFI" = 1 ] && [ "$ARCH" != amd64 ]; then
    echo "ERROR: UEFI / Secure Boot tests need the amd64 edition (i386 is BIOS-only)." >&2
    exit 1
fi

VARS_TMP=""
cleanup() {
    [ -n "$VARS_TMP" ] && rm -f "$VARS_TMP"
    return 0
}
trap cleanup EXIT

ovmf_find() {
    local p
    for p in "$@"; do
        if [ -f "$p" ]; then
            echo "$p"
            return 0
        fi
    done
    return 1
}

# Machine and firmware options come first; -machine must precede devices.
MACHINE_ARGS=()
if [ "$UEFI" = 1 ]; then
    if [ "$SECUREBOOT" = 1 ]; then
        CODE="${OVMF_CODE:-$(ovmf_find \
            /usr/share/OVMF/OVMF_CODE_4M.secboot.fd \
            /usr/share/OVMF/OVMF_CODE_2M.secboot.fd \
            /usr/share/OVMF/OVMF_CODE.secboot.fd \
            /usr/share/ovmf/OVMF_CODE.secboot.fd || true)}"
        VARS_SRC="${OVMF_VARS:-$(ovmf_find \
            /usr/share/OVMF/OVMF_VARS_4M.ms.fd \
            /usr/share/OVMF/OVMF_VARS_2M.ms.fd \
            /usr/share/OVMF/OVMF_VARS.ms.fd \
            /usr/share/ovmf/OVMF_VARS.ms.fd || true)}"
        [ -n "$CODE" ] && [ -n "$VARS_SRC" ] || {
            echo "ERROR: OVMF Secure Boot firmware not found (install ovmf, or set OVMF_CODE/OVMF_VARS)." >&2
            exit 1
        }
        # SMM is required for Secure Boot variable protection.
        MACHINE_ARGS+=(-machine q35,smm=on
                       -global driver=cfi.pflash01,property=secure,value=on)
    else
        CODE="${OVMF_CODE:-$(ovmf_find \
            /usr/share/OVMF/OVMF_CODE_4M.fd \
            /usr/share/OVMF/OVMF_CODE_2M.fd \
            /usr/share/OVMF/OVMF_CODE.fd \
            /usr/share/ovmf/OVMF_CODE.fd || true)}"
        VARS_SRC="${OVMF_VARS:-$(ovmf_find \
            /usr/share/OVMF/OVMF_VARS_4M.fd \
            /usr/share/OVMF/OVMF_VARS_2M.fd \
            /usr/share/OVMF/OVMF_VARS.fd \
            /usr/share/ovmf/OVMF_VARS.fd || true)}"
        [ -n "$CODE" ] && [ -n "$VARS_SRC" ] || {
            echo "ERROR: OVMF firmware not found (install ovmf, or set OVMF_CODE/OVMF_VARS)." >&2
            exit 1
        }
        MACHINE_ARGS+=(-machine q35)
    fi
    # The NVRAM template must be writable, so boot from a private copy.
    VARS_TMP="$(mktemp "${TMPDIR:-/tmp}/moth-ovmf-vars.XXXXXX")"
    cp "$VARS_SRC" "$VARS_TMP"
    MACHINE_ARGS+=(-drive "if=pflash,format=raw,readonly=on,file=$CODE"
                   -drive "if=pflash,format=raw,file=$VARS_TMP")
fi

ARGS=("${MACHINE_ARGS[@]}" -m "$RAM" -cpu "$CPU" -nic user,model=e1000 -vga std)

if [ "$BOOT_DISK" = 1 ]; then
    if [ "$TARGET" = amd64-tv ]; then
        echo "ERROR: the TV edition is an ISO only; there is no disk image." >&2
        exit 1
    fi
    IMGZ="$ROOT/out/moth-13-$ARCH.img.zst"
    IMG="$ROOT/build/moth-13-$ARCH.img"
    [ -f "$IMGZ" ] || {
        echo "ERROR: no disk image in $ROOT/out. Build it first: ./scripts/make-disk-image.sh $ARCH" >&2
        exit 1
    }
    mkdir -p "$ROOT/build"
    if [ ! -f "$IMG" ] || [ "$IMGZ" -nt "$IMG" ]; then
        echo "Decompressing $IMGZ"
        zstd -d -f "$IMGZ" -o "$IMG" >/dev/null
    fi
    ARGS+=(-drive "file=$IMG,format=raw,if=ide" -boot c)
else
    ISO="$ROOT/out/$ISO_NAME"
    if [ "$TARGET" != amd64-tv ]; then
        [ -f "$ISO" ] || ISO="$ROOT/out/moth-13-$ARCH-cli.iso"
    fi
    [ -f "$ISO" ] || {
        echo "ERROR: no ISO for $TARGET in $ROOT/out. Build it first: ./scripts/build.sh $TARGET" >&2
        exit 1
    }
    ARGS+=(-cdrom "$ISO" -boot d)
fi

if [ "$PERSISTENCE" = 1 ]; then
    IMG="$ROOT/build/persistence-$TARGET.img"
    mkdir -p "$ROOT/build"
    if [ ! -f "$IMG" ]; then
        echo "Creating 512M persistence disk at $IMG"
        TMP="$(mktemp -d)"
        printf '/ union\n' > "$TMP/persistence.conf"
        truncate -s 512M "$IMG"
        mke2fs -q -t ext4 -F -L persistence -d "$TMP" "$IMG"
        rm -rf "$TMP"
    fi
    ARGS+=(-drive "file=$IMG,format=raw,if=ide")
fi

RUN=()
if [ -n "${QEMU_TIMEOUT:-}" ]; then
    command -v timeout >/dev/null 2>&1 || {
        echo "ERROR: QEMU_TIMEOUT is set but timeout(1) is not available." >&2
        exit 1
    }
    RUN=(timeout --kill-after=10 "$QEMU_TIMEOUT")
fi

if [ -n "${SERIAL_SOCK:-}" ]; then
    rm -f "$SERIAL_SOCK"
    "${RUN[@]}" "$QEMU" "${ARGS[@]}" -display none \
        -serial "unix:$SERIAL_SOCK,server=on,wait=off"
elif [ "${SERIAL:-0}" = "1" ]; then
    "${RUN[@]}" "$QEMU" "${ARGS[@]}" -display none -serial mon:stdio
else
    "${RUN[@]}" "$QEMU" "${ARGS[@]}"
fi
