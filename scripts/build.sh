#!/bin/bash
# Build a MOTH OS ISO. Usage: ./scripts/build.sh [i386|amd64]
set -euo pipefail

ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
ARCH="${1:-i386}"
DIST="${DIST:-bookworm}"
SNAPSHOT="${SNAPSHOT:-}"

case "$ARCH" in
    i386)  FLAVOUR="686" ;;
    amd64) FLAVOUR="amd64" ;;
    *)
        echo "usage: $0 [i386|amd64]" >&2
        exit 1
        ;;
esac

if [ "$(id -u)" -ne 0 ]; then
    exec sudo -E -- "$0" "$@"
fi

MIRROR="${MIRROR:-http://deb.debian.org/debian}"
SEC_MIRROR="${SEC_MIRROR:-http://security.debian.org/debian-security}"
if [ -n "$SNAPSHOT" ]; then
    MIRROR="http://snapshot.debian.org/archive/debian/$SNAPSHOT"
    SEC_MIRROR="http://snapshot.debian.org/archive/debian-security/$SNAPSHOT"
fi

# live-build is not reliable with spaces in the working path, so build in /var/tmp.
WORK="${WORK:-/var/tmp/moth-build}"
BUILD="$WORK/$ARCH"

command -v lb >/dev/null 2>&1 || {
    echo "ERROR: live-build is not installed. Run ./scripts/setup-host.sh first." >&2
    exit 1
}
command -v debootstrap >/dev/null 2>&1 || {
    echo "ERROR: debootstrap is not installed. Run ./scripts/setup-host.sh first." >&2
    exit 1
}

mkdir -p "$ROOT/out"
rm -rf "$BUILD"
mkdir -p "$BUILD/auto"
cp -a "$ROOT/config/." "$BUILD/config/"

# Helium only ships x86_64/arm64 builds. Stage the pinned browser tarball in
# the amd64 tree; the i386 edition installs Debian's Firefox ESR instead.
if [ "$ARCH" = amd64 ]; then
    "$ROOT/scripts/fetch-helium.sh" \
        "$BUILD/config/includes.chroot" "$WORK/cache"
fi

# Build the update packages (moth-*) and stage the
# ones for this architecture. A chroot hook installs them, so the image ships
# with dpkg ownership and later updates come through the MOTH OS apt repo.
# 13.0.0 is the MOTH OS release; override with VERSION=... when needed.
PKG_VERSION="${VERSION:-13.0.0}"
VERSION="$PKG_VERSION" "$ROOT/scripts/make-packages.sh" >/dev/null
DEBDIR="$BUILD/config/includes.chroot/var/cache/moth-debs"
mkdir -p "$DEBDIR"
cp "$ROOT"/repo/*_"$ARCH".deb "$ROOT"/repo/*_all.deb "$DEBDIR"/

# Yami is amd64-only and its shell needs sway to stack newer layer-shell
# surfaces above older ones (its dim layer is created before the modal layer).
# bookworm's sway 1.7 does the opposite, so stage the patched Debian package
# in the live image; install-to-disk installs it with the Yami desktop.
if [ "$ARCH" = amd64 ]; then
    SWAY_DEB="$("$ROOT/scripts/build-sway.sh" "$ARCH" "$WORK/sway")"
    install -d "$BUILD/config/includes.chroot/usr/share/moth/packages"
    install -m 0644 "$SWAY_DEB" \
        "$BUILD/config/includes.chroot/usr/share/moth/packages/sway.deb"
fi

# This live-build (3.0~a57) only executes hooks from config/hooks/*.chroot,
# while the project keeps them in the modern config/hooks/live/ layout.
mkdir -p "$BUILD/config/hooks"
cp "$ROOT"/config/hooks/live/*.chroot "$BUILD/config/hooks/"

# Ubuntu's live-build expects Ubuntu's syslinux layout (/usr/lib/syslinux/),
# Debian 12 ships isolinux.bin in /usr/lib/ISOLINUX/ and modules in
# /usr/lib/syslinux/modules/bios/. Use our own splash-free theme (avoids the
# rsvg dependency) and copy the binaries in dereferenced.
BOOT="$BUILD/config/bootloaders/isolinux"
rm -rf "$BOOT"
cp -a "$ROOT/config/bootloaders/isolinux" "$BOOT"
cp -L /usr/lib/ISOLINUX/isolinux.bin "$BOOT/isolinux.bin"
for m in vesamenu.c32 menu.c32 ldlinux.c32 libcom32.c32 libutil.c32; do
    cp -L "/usr/lib/syslinux/modules/bios/$m" "$BOOT/$m"
done

# This Ubuntu live-build unconditionally unpacks an Ubuntu gfxboot "bootlogo"
# archive. An empty cpio archive satisfies that step for a plain text menu.
_tmp="$(mktemp -d)"
( cd "$_tmp" && ls -1 | cpio --quiet -o ) > "$BOOT/bootlogo"
rm -rf "$_tmp"

# Ubuntu's old live-build uses the pre-bookworm "bookworm/updates" security
# suite, so disable its automatic security repo and add the correct one.
mkdir -p "$BUILD/config/archives"
cat > "$BUILD/config/archives/moth-security.list.chroot" <<EOF
deb $SEC_MIRROR @DISTRIBUTION@-security @ARCHIVE_AREAS@
EOF

# Kernel command line of the live system. It is used by the BIOS (isolinux)
# menu and by the UEFI GRUB menu, so both boot paths start the same system.
BOOTAPPEND="components quiet loglevel=3 hostname=moth console=tty0 console=ttyS0,115200 persistence persistence-encryption=none live-config.nox11autologin"
BOOTAPPEND_FAILSAFE="noapic noapm nodma nomce nolapic nosmp"

cat > "$BUILD/auto/config" <<EOF
#!/bin/sh
set -e
lb config noauto \\
    --mode debian \\
    --distribution "$DIST" \\
    --architecture "$ARCH" \\
    --bootstrap debootstrap \\
    --binary-images iso-hybrid \\
    --bootloader syslinux \\
    --linux-flavours "$FLAVOUR" \\
    --archive-areas "main contrib non-free-firmware" \\
    --apt-recommends false \\
    --apt-indices false \\
    --apt-source-archives false \\
    --security false \\
    --debian-installer false \\
    --firmware-chroot false \\
    --firmware-binary false \\
    --memtest none \\
    --win32-loader false \\
    --initramfs live-boot \\
    --initsystem systemd \\
    --mirror-bootstrap "$MIRROR" \\
    --mirror-chroot "$MIRROR" \\
    --mirror-binary "$MIRROR" \\
    --mirror-chroot-security "$SEC_MIRROR" \\
    --mirror-binary-security "$SEC_MIRROR" \\
    --iso-application "MOTH OS" \\
    --iso-preparer "MOTH OS build" \\
    --iso-publisher "MOTH OS" \\
    --iso-volume "MOTH_13" \\
    --bootappend-live "$BOOTAPPEND" \\
    --checksums sha256 \\
    --compression xz
# lb_binary_syslinux labels the single-flavour entries with LB_LINUX_FLAVOUR.
echo 'LB_LINUX_FLAVOUR="$FLAVOUR"' >> config/chroot
EOF
chmod 0755 "$BUILD/auto/config"

echo "==> MOTH OS $DIST / $ARCH"
echo "    mirror: $MIRROR"
echo "    build:  $BUILD"
echo

cd "$BUILD"
lb build

if [ "$ARCH" = amd64 ]; then
    # --- UEFI + Secure Boot boot image -------------------------------------
    # The amd64 ISO gets a second boot path: a FAT ESP holding Debian's
    # Microsoft-signed shim, Debian's signed GRUB and this menu. Firmware in
    # UEFI mode (with or without Secure Boot) starts BOOTX64.EFI -> grubx64.efi
    # -> the signed Debian kernel from the ISO, the same /live/vmlinuz that
    # isolinux boots on BIOS.
    echo "==> Building the UEFI boot image (shim + signed GRUB)"
    GRUB_CFG="$BUILD/moth-efi-grub.cfg"
    # Each entry finds the ISO9660 volume by its label and falls back to the
    # kernel file, so the menu works from CD, USB and Ventoy alike.
    cat > "$GRUB_CFG" <<EOF
set default=0
set timeout=5

menuentry "MOTH OS 13 (bookworm) -- Live" {
    search --no-floppy --set=root --label MOTH_13
    if [ ! -e /live/vmlinuz ]; then
        search --no-floppy --set=root --file /live/vmlinuz
    fi
    linux /live/vmlinuz boot=live config $BOOTAPPEND
    initrd /live/initrd.img
}

menuentry "MOTH OS 13 (bookworm) -- Live (failsafe)" {
    search --no-floppy --set=root --label MOTH_13
    if [ ! -e /live/vmlinuz ]; then
        search --no-floppy --set=root --file /live/vmlinuz
    fi
    linux /live/vmlinuz boot=live config $BOOTAPPEND $BOOTAPPEND_FAILSAFE
    initrd /live/initrd.img
}

menuentry "MOTH OS 13 (bookworm) -- Live (serial console)" {
    search --no-floppy --set=root --label MOTH_13
    if [ ! -e /live/vmlinuz ]; then
        search --no-floppy --set=root --file /live/vmlinuz
    fi
    linux /live/vmlinuz boot=live config $BOOTAPPEND console=ttyS0,115200
    initrd /live/initrd.img
}
EOF
    "$ROOT/scripts/make-efi-image.sh" "$BUILD/chroot" "$GRUB_CFG" "$BUILD/moth-efi.img"
    mkdir -p "$BUILD/binary/boot/grub"
    install -m 0644 "$BUILD/moth-efi.img" "$BUILD/binary/boot/grub/efi.img"
    # Debian's signed GRUB has the hard-coded prefix /EFI/debian and its
    # embedded early config, when that prefix is not reachable, does
    #   search --file --set=root /.disk/info ; set prefix=($root)/boot/grub
    # and then sources $prefix/grub.cfg (or $cmdpath/grub.cfg). When the ISO
    # is booted through El Torito (CD-ROM, OVMF -cdrom) the ESP image is not
    # a filesystem GRUB can see, so the menu is also placed on the ISO9660
    # root at all three paths the early config can pick. USB boots find it in
    # the ESP (or here) as well.
    mkdir -p "$BUILD/binary/EFI/debian" "$BUILD/binary/EFI/BOOT"
    install -m 0644 "$GRUB_CFG" "$BUILD/binary/EFI/debian/grub.cfg"
    install -m 0644 "$GRUB_CFG" "$BUILD/binary/EFI/BOOT/grub.cfg"
    install -m 0644 "$GRUB_CFG" "$BUILD/binary/boot/grub/grub.cfg"

    MBR_TEMPLATE=""
    for t in /usr/lib/ISOLINUX/isohdpfx.bin \
             /usr/lib/syslinux/mbr/isohdpfx.bin \
             /usr/share/syslinux/isohdpfx.bin; do
        if [ -f "$t" ]; then
            MBR_TEMPLATE="$t"
            break
        fi
    done
    if [ -z "$MBR_TEMPLATE" ]; then
        MBR_TEMPLATE="$(dpkg -L syslinux-common isolinux 2>/dev/null |
            grep -m1 '/isohdpfx\.bin$' || true)"
    fi
    if [ -z "$MBR_TEMPLATE" ] || [ ! -f "$MBR_TEMPLATE" ]; then
        echo "ERROR: isohdpfx.bin not found. Run ./scripts/setup-host.sh first." >&2
        exit 1
    fi
    command -v xorriso >/dev/null 2>&1 || {
        echo "ERROR: xorriso is not installed. Run ./scripts/setup-host.sh first." >&2
        exit 1
    }

    # Repack the binary tree as a BIOS + UEFI hybrid ISO. BIOS keeps the
    # isolinux El Torito image and the isohybrid MBR; UEFI gets the ESP as an
    # El Torito EFI image (platform 0xEF) that is also listed as an MBR 0xEF /
    # GPT partition, so a dd'ed USB stick boots on UEFI firmware as well.
    # The ISO options mirror what live-build's genisoimage stage used
    # (-r -J -l), with -joliet-long for long names.
    echo "==> Building the BIOS + UEFI hybrid ISO"
    ISO="$BUILD/moth-13-${ARCH}-hybrid.iso"
    rm -f "$ISO" "$BUILD/binary/isolinux/boot.cat"
    xorriso -as mkisofs \
        -r -J -joliet-long -l \
        -V "MOTH_13" \
        -A "MOTH OS" -p "MOTH OS build" -P "MOTH OS" \
        -isohybrid-mbr "$MBR_TEMPLATE" \
        -c isolinux/boot.cat \
        -b isolinux/isolinux.bin -no-emul-boot -boot-load-size 4 -boot-info-table \
        -eltorito-alt-boot \
        -e boot/grub/efi.img -no-emul-boot -isohybrid-gpt-basdat \
        -o "$ISO" "$BUILD/binary" >/dev/null
else
    # i386 stays BIOS-only: Debian ships no Microsoft-signed 32-bit shim, so
    # Secure Boot is not possible there.
    ISO="$(find "$BUILD" -maxdepth 1 \( -name '*.hybrid.iso' -o -name '*.iso' \) -print -quit)"
fi
if [ -z "$ISO" ] || [ ! -s "$ISO" ]; then
    echo "ERROR: build finished but no ISO was produced." >&2
    exit 1
fi

OUT="$ROOT/out/moth-13-${ARCH}-desktop.iso"
install -m 0644 "$ISO" "$OUT"
sha256sum "$OUT" > "$OUT.sha256"

if [ "$ARCH" = amd64 ]; then
    # Fail the build if either boot path is missing from the finished ISO.
    ELTORITO="$(xorriso -indev "$OUT" -report_el_torito plain 2>/dev/null || true)"
    if ! grep -q 'efi.img' <<<"$ELTORITO"; then
        echo "ERROR: $OUT has no UEFI boot image." >&2
        exit 1
    fi
    if ! grep -q 'isolinux.bin' <<<"$ELTORITO"; then
        echo "ERROR: $OUT lost its BIOS (isolinux) boot image." >&2
        exit 1
    fi
    echo "==> Boot paths: BIOS (isolinux) + UEFI/Secure Boot (shim + signed GRUB)"
fi

PKG="$(find "$BUILD" -maxdepth 1 -name 'live-image-*.packages' -print -quit || true)"
if [ -n "$PKG" ]; then
    cp "$PKG" "$ROOT/out/moth-13-${ARCH}-desktop-packages.txt"
fi

echo
echo "==> Done: $OUT"
ls -lh "$OUT"
