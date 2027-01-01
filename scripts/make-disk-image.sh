#!/bin/bash
# Build a raw disk image from a completed build.
# Usage: [SIZE=2G] ./scripts/make-disk-image.sh [i386|amd64]
#
# i386: MBR + ext4, BIOS GRUB only.
# amd64: MBR + ESP (FAT32) + ext4, BIOS GRUB (i386-pc) and UEFI Secure Boot
#        GRUB (shim-signed + grub-efi-amd64-signed), so the image boots on
#        BIOS and on UEFI firmware with Secure Boot enabled.
set -euo pipefail

ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
ARCH="${1:-i386}"
WORK="${WORK:-/var/tmp/moth-build}"

if [ "$(id -u)" -ne 0 ]; then
    exec sudo -E -- "$0" "$@"
fi

CHROOT="$WORK/$ARCH/chroot"
[ -d "$CHROOT" ] || {
    echo "ERROR: $CHROOT not found. Build first: ./scripts/build.sh $ARCH" >&2
    exit 1
}

if [ "$ARCH" = amd64 ]; then
    for f in "$CHROOT/usr/lib/shim/shimx64.efi.signed" \
             "$CHROOT/usr/lib/grub/x86_64-efi-signed/grubx64.efi.signed"; do
        [ -f "$f" ] || {
            echo "ERROR: $f is missing from the chroot; rebuild with ./scripts/build.sh amd64." >&2
            exit 1
        }
    done
fi

# dpkg needs start-stop-daemon. live-build moves it aside while it works, and an
# interrupted run can leave it missing; shipping that would break apt.
if [ ! -x "$CHROOT/sbin/start-stop-daemon" ] &&
   [ ! -x "$CHROOT/usr/sbin/start-stop-daemon" ]; then
    echo "ERROR: start-stop-daemon missing from $CHROOT" >&2
    exit 1
fi

# Package indexes and apt caches are rebuilt on first boot; keep them out of
# the image so releases do not carry a stale copy.
rm -rf "$CHROOT"/var/lib/apt/lists/*
rm -f "$CHROOT"/var/cache/apt/*.bin "$CHROOT"/var/cache/apt/archives/*.deb

mkdir -p "$ROOT/out"
MNT=""
LOOP=""

cleanup() {
    set +e
    if [ -n "$MNT" ] && mountpoint -q "$MNT" 2>/dev/null; then
        for d in dev proc sys run; do
            umount "$MNT/$d" 2>/dev/null
        done
        umount -R "$MNT" 2>/dev/null
    fi
    [ -n "$MNT" ] && rmdir "$MNT" 2>/dev/null
    [ -n "$LOOP" ] && losetup -d "$LOOP" 2>/dev/null
    return 0
}
trap cleanup EXIT

USED_MB="$(du -sm "$CHROOT" | cut -f1)"
SIZE="${SIZE:-$((USED_MB + 1024))M}"

IMG="$ROOT/out/moth-13-$ARCH.img"
rm -f "$IMG" "$IMG.zst" "$IMG.zst.sha256"

echo "==> Creating $SIZE image ($USED_MB MB used in chroot)"
truncate -s "$SIZE" "$IMG"

ESP_PART=""
if [ "$ARCH" = amd64 ]; then
    # Partition 1 is the EFI System Partition (FAT32, 256 MiB), partition 2
    # the ext4 root. The MBR stays in charge for BIOS boot: grub-pc embeds
    # core.img in the post-MBR gap before partition 1.
    parted -s "$IMG" mklabel msdos
    parted -s "$IMG" mkpart primary fat32 2MiB 258MiB
    parted -s "$IMG" set 1 esp on
    parted -s "$IMG" mkpart primary ext4 258MiB 100%
    parted -s "$IMG" set 2 boot on
else
    parted -s "$IMG" mklabel msdos
    parted -s "$IMG" mkpart primary ext4 2MiB 100%
    parted -s "$IMG" set 1 boot on
fi

LOOP="$(losetup --find --show -P "$IMG")"
if [ "$ARCH" = amd64 ]; then
    ESP_PART="${LOOP}p1"
    PART="${LOOP}p2"
    mkfs.vfat -F 32 -n MOTHEFI "$ESP_PART" >/dev/null
else
    PART="${LOOP}p1"
fi
mkfs.ext4 -F -L moth "$PART" >/dev/null

MNT="$(mktemp -d)"
mount "$PART" "$MNT"

echo "==> Copying root filesystem"
rsync -aHAX --numeric-ids \
    --exclude=/proc/* --exclude=/sys/* --exclude=/dev/* --exclude=/run/* \
    --exclude=/tmp/* --exclude=/var/tmp/* --exclude=/mnt/* --exclude=/media/* \
    --exclude=/boot/efi/* \
    "$CHROOT/" "$MNT/"

# Mount the ESP only after the rsync: writing into a FAT mount as root makes
# rsync fail on ownership/permission updates.
if [ -n "$ESP_PART" ]; then
    mkdir -p "$MNT/boot/efi"
    mount "$ESP_PART" "$MNT/boot/efi"
fi

ROOT_UUID="$(blkid -s UUID -o value "$PART")"
if [ -n "$ESP_PART" ]; then
    ESP_UUID="$(blkid -s UUID -o value "$ESP_PART")"
    cat > "$MNT/etc/fstab" <<EOF
UUID=$ROOT_UUID  /  ext4  errors=remount-ro  0  1
UUID=$ESP_UUID  /boot/efi  vfat  umask=0077  0  2
EOF
else
    cat > "$MNT/etc/fstab" <<EOF
UUID=$ROOT_UUID  /  ext4  errors=remount-ro  0  1
EOF
fi

echo moth > "$MNT/etc/hostname"
cat > "$MNT/etc/hosts" <<'EOF'
127.0.0.1 localhost
127.0.1.1 moth
::1 localhost ip6-localhost ip6-loopback
EOF

rm -f "$MNT/etc/machine-id"
touch "$MNT/etc/machine-id"

# The disk image is an installed system: require the password for sudo, but
# autologin on tty1 and let /etc/profile.d/moth-desktop-autostart.sh start the
# desktop. Ctrl+Alt+F2 still gives a console. Credentials are user / live.
rm -f "$MNT/etc/sudoers.d/moth-live"
install -d "$MNT/etc/moth"
: > "$MNT/etc/moth/installed"
install -d "$MNT/etc/systemd/system/getty@tty1.service.d"
cat > "$MNT/etc/systemd/system/getty@tty1.service.d/autologin.conf" <<'EOF'
[Service]
ExecStart=
ExecStart=-/sbin/agetty --autologin user --noclear %I $TERM
EOF

# The installer launcher entry and its live-only PolicyKit rule are for live
# media only.
rm -f "$MNT/usr/share/applications/moth-install.desktop"
rm -f "$MNT/etc/polkit-1/rules.d/50-moth-live-installer.rules"

# The chroot is branded for the live session; the disk image boots installed.
case "$ARCH" in
    amd64) BROWSER_NAME="Helium" ;;
    i386)  BROWSER_NAME="Firefox ESR" ;;
    *)     BROWSER_NAME="none" ;;
esac

cat > "$MNT/etc/motd" <<EOF

  MOTH OS // 13 (bookworm)
  ========================

  Desktop:           Openbox + deshell
  Session:           starts automatically on tty1 (Ctrl+Alt+F2 for a console)
  Browser:           $BROWSER_NAME
  Network:           ip -br a ; cat /etc/resolv.conf
  SSH:               disabled (sudo mothctl ssh on)
  Firewall:          default-deny inbound (mothctl firewall list)
  Low-RAM status:    mothctl mem    (or: sudo zramctl ; free -h)
  Dim / Low-Power:   mothctl dim toggle   (or the panel dim button)
  Updates:           sudo apt update && sudo apt full-upgrade
  Control center:    mothctl        (sudo mothctl: firewall, ssh, cocoon, lamp)
  Presets:           mothctl preset list

  User: user / live   (sudo asks for the password)
  Docs: /usr/share/doc/moth/README.md

EOF

for d in dev proc sys run; do
    mkdir -p "$MNT/$d"
    mount --bind "/$d" "$MNT/$d"
done

# Host keys for the image (needs /dev/urandom).
rm -f "$MNT"/etc/ssh/ssh_host_* 2>/dev/null || true
chroot "$MNT" ssh-keygen -A >/dev/null 2>&1 || true

cat > "$MNT/etc/default/grub" <<'EOF'
GRUB_DEFAULT=0
GRUB_TIMEOUT=3
GRUB_DISTRIBUTOR="MOTH OS"
GRUB_CMDLINE_LINUX_DEFAULT="quiet console=tty0 console=ttyS0,115200"
GRUB_CMDLINE_LINUX=""
GRUB_DISABLE_OS_PROBER=true
EOF

echo "==> Installing GRUB"

# write_efi_stub MNT ROOT_UUID PREFIX
# Debian's signed GRUB has the hard-coded prefix /EFI/debian, and shim loads
# grubx64.efi from its own directory. The stub searches the root filesystem by
# UUID and hands over to the real /boot/grub/grub.cfg written by update-grub.
# Copies are placed in EFI/debian (signed GRUB's prefix), EFI/BOOT (removable
# fallback path used by firmware without an NVRAM entry) and EFI/moth.
write_efi_stub() {
    local mnt="$1" uuid="$2" prefix="$3"
    local esp="$mnt/boot/efi"
    local shim="$mnt/usr/lib/shim/shimx64.efi.signed"
    local grub="$mnt/usr/lib/grub/x86_64-efi-signed/grubx64.efi.signed"
    local cfg
    cfg="$(mktemp)"
    cat > "$cfg" <<EOF
search.fs_uuid $uuid root
set prefix=(\$root)'$prefix'
configfile \$prefix/grub.cfg
EOF
    install -d "$esp/EFI/debian" "$esp/EFI/BOOT" "$esp/EFI/moth"
    install -m 0644 "$cfg" "$esp/EFI/debian/grub.cfg"
    install -m 0644 "$cfg" "$esp/EFI/BOOT/grub.cfg"
    install -m 0644 "$cfg" "$esp/EFI/moth/grub.cfg"
    install -m 0644 "$shim" "$esp/EFI/debian/shimx64.efi"
    install -m 0644 "$grub" "$esp/EFI/debian/grubx64.efi"
    install -m 0644 "$shim" "$esp/EFI/BOOT/BOOTX64.EFI"
    install -m 0644 "$grub" "$esp/EFI/BOOT/grubx64.efi"
    rm -f "$cfg"
}

chroot "$MNT" grub-install --target=i386-pc --recheck "$LOOP" >/dev/null
if [ -n "$ESP_PART" ]; then
    # --uefi-secure-boot installs shim + signed GRUB; --force-extra-removable
    # also writes the EFI/BOOT/BOOTX64.EFI fallback path; --no-nvram keeps the
    # image bootable on any machine without registering a host-specific entry.
    chroot "$MNT" grub-install --target=x86_64-efi \
        --efi-directory=/boot/efi --bootloader-id=moth \
        --uefi-secure-boot --no-nvram --force-extra-removable --recheck >/dev/null
    write_efi_stub "$MNT" "$ROOT_UUID" "/boot/grub"
fi
chroot "$MNT" update-grub >/dev/null

sync
cleanup
trap - EXIT

echo "==> Compressing"
zstd -19 -T0 -f "$IMG" -o "$IMG.zst"
rm -f "$IMG"
sha256sum "$IMG.zst" > "$IMG.zst.sha256"

ls -lh "$IMG.zst"
