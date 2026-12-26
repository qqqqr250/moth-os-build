#!/bin/bash
# Build the EFI System Partition image that is embedded in the amd64 live ISO.
#
# The image is a small FAT16 filesystem carrying Debian's Microsoft-signed
# shim (shim-signed) and Debian-signed GRUB (grub-efi-amd64-signed) plus the
# GRUB menu (grub.cfg). scripts/build.sh adds it to the ISO as an El Torito
# EFI boot image (platform 0xEF), so the same ISO boots on BIOS (isolinux) and
# on UEFI firmware with Secure Boot enabled.
#
# Usage: ./scripts/make-efi-image.sh CHROOT GRUB_CFG OUTPUT [SIZE_MB]
#
# El Torito EFI images are limited to 65535 blocks of 512 bytes (32 MiB - 512),
# so the default size is 20 MiB.
set -euo pipefail

if [ "$#" -lt 3 ]; then
    echo "usage: $0 CHROOT GRUB_CFG OUTPUT [SIZE_MB]" >&2
    exit 2
fi

CHROOT="$1"
GRUB_CFG="$2"
OUT="$3"
SIZE_MB="${4:-20}"

case "$SIZE_MB" in
    ''|*[!0-9]*)
        echo "ERROR: SIZE_MB must be a number." >&2
        exit 1
        ;;
esac
if [ "$SIZE_MB" -lt 4 ] || [ "$SIZE_MB" -gt 31 ]; then
    echo "ERROR: EFI image size must be between 4 and 31 MiB (got ${SIZE_MB})." >&2
    exit 1
fi

# Paths shipped by Debian bookworm's shim-signed and grub-efi-amd64-signed.
SHIM="$CHROOT/usr/lib/shim/shimx64.efi.signed"
GRUB="$CHROOT/usr/lib/grub/x86_64-efi-signed/grubx64.efi.signed"
for f in "$SHIM" "$GRUB"; do
    [ -f "$f" ] || {
        echo "ERROR: $f is missing; install shim-signed and grub-efi-amd64-signed in the chroot." >&2
        exit 1
    }
done
[ -f "$GRUB_CFG" ] || {
    echo "ERROR: $GRUB_CFG not found." >&2
    exit 1
}

for tool in mkfs.fat mmd mcopy; do
    command -v "$tool" >/dev/null 2>&1 || {
        echo "ERROR: $tool not found. Run ./scripts/setup-host.sh first." >&2
        exit 1
    }
done

# Make sure the files fit before creating the image.
SHIM_SZ="$(stat -c %s "$SHIM")"
GRUB_SZ="$(stat -c %s "$GRUB")"
CFG_SZ="$(stat -c %s "$GRUB_CFG")"
NEED_SZ=$(( SHIM_SZ * 2 + GRUB_SZ * 2 + CFG_SZ * 2 + 262144 ))
if [ "$NEED_SZ" -gt $(( SIZE_MB * 1024 * 1024 )) ]; then
    echo "ERROR: shim + GRUB need $(( NEED_SZ / 1024 )) KiB, which does not fit in ${SIZE_MB} MiB." >&2
    exit 1
fi

rm -f "$OUT"
mkdir -p "$(dirname "$OUT")"
# -C creates the image file; the size argument is in 1 KiB blocks.
mkfs.fat -C -F 16 -n MOTHEFI "$OUT" "$(( SIZE_MB * 1024 ))" >/dev/null

export MTOOLS_SKIP_CHECK=1
mmd -i "$OUT" ::/EFI
mmd -i "$OUT" ::/EFI/BOOT
mmd -i "$OUT" ::/EFI/debian

# /EFI/BOOT/BOOTX64.EFI is the removable-media fallback path UEFI firmware
# uses when no NVRAM boot entry exists; shim loads grubx64.efi from its own
# directory. Debian's signed GRUB has the hard-coded prefix /EFI/debian, so
# the same files and grub.cfg are also placed there.
mcopy -i "$OUT" "$SHIM" ::/EFI/BOOT/BOOTX64.EFI
mcopy -i "$OUT" "$GRUB" ::/EFI/BOOT/grubx64.efi
mcopy -i "$OUT" "$GRUB_CFG" ::/EFI/BOOT/grub.cfg
mcopy -i "$OUT" "$SHIM" ::/EFI/debian/shimx64.efi
mcopy -i "$OUT" "$GRUB" ::/EFI/debian/grubx64.efi
mcopy -i "$OUT" "$GRUB_CFG" ::/EFI/debian/grub.cfg

echo "==> EFI image: $OUT ($(du -h "$OUT" | cut -f1), shim $(du -h "$SHIM" | cut -f1), GRUB $(du -h "$GRUB" | cut -f1))"
