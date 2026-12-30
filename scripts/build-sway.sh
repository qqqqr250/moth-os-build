#!/bin/bash
# Build the patched Debian sway 1.7 package for MOTH OS.
#
# bookworm ships sway 1.7, which stacks the oldest layer-shell surface on top
# of newer ones in the same layer. Yami's shell creates its dim layer before
# the modal layer (wizard, settings, launcher), expecting the newer modal to
# be on top; on sway 1.7 the dim layer covers the modal and takes all clicks.
# packaging/sway/0007-layer-shell-newer-surfaces-on-top.patch makes sway 1.7
# append new layer surfaces so later ones win, like newer sway releases.
# packaging/sway/0008-xkb-switch-layout.patch backports sway 1.8's
# xkb_switch_layout fix: grouped keyboards share a layout, so relative
# next/prev switching must compute every device's target index first. Without
# it Yami's panel layout switcher is a no-op when two keyboards are grouped.
#
# The package is built inside a throwaway Debian bookworm chroot with the
# stock Debian packaging, so its dependencies match bookworm exactly. build.sh
# stages the result in the live image for install-to-disk to install with the
# Yami desktop.
#
# Usage: ./scripts/build-sway.sh [amd64] [OUTPUT_DIR]
set -euo pipefail

ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
ARCH="${1:-amd64}"
OUT="${2:-${SWAY_BINOUT:-$ROOT/.cache/sway}}"
SUITE="${SWAY_SUITE:-bookworm}"
MIRROR="${MIRROR:-http://deb.debian.org/debian}"
SEC_MIRROR="${SEC_MIRROR:-http://security.debian.org/debian-security}"
PATCH="$ROOT/packaging/sway/0007-layer-shell-newer-surfaces-on-top.patch"
PATCH2="$ROOT/packaging/sway/0008-xkb-switch-layout.patch"
VERSION="1.7-6+moth2"

case "$ARCH" in
    amd64) ;;
    *)
        echo "usage: $0 [amd64] [OUTPUT_DIR]" >&2
        exit 1
        ;;
esac

for p in "$PATCH" "$PATCH2"; do
    [ -f "$p" ] || {
        echo "ERROR: $p is missing." >&2
        exit 1
    }
done

if [ "$(id -u)" -ne 0 ]; then
    exec sudo -E -- "$0" "$@"
fi

mkdir -p "$OUT"
DEB="$OUT/sway_${VERSION}_${ARCH}.deb"
if [ -s "$DEB" ]; then
    echo "$DEB"
    exit 0
fi

command -v debootstrap >/dev/null 2>&1 || {
    echo "ERROR: debootstrap is not installed. Run ./scripts/setup-host.sh first." >&2
    exit 1
}

CHROOT="$(mktemp -d "${TMPDIR:-/tmp}/moth-sway-${ARCH}.XXXXXX")"
cleanup() {
    rm -rf "$CHROOT"
}
trap cleanup EXIT

echo "==> Bootstrapping Debian $SUITE ($ARCH) for sway 1.7" >&2
debootstrap --variant=minbase --arch="$ARCH" "$SUITE" "$CHROOT" "$MIRROR" >/dev/null

# debootstrap copies the host's resolver into the chroot. On CI runners that
# is a local stub (127.0.0.53) which stops answering under the apt burst, and
# "apt-get source sway" then dies with "Temporary failure resolving
# 'deb.debian.org'". Use the host's real nameservers plus public fallbacks,
# like the main build chroot does. Re-applied after the package installs in
# case a maintainer script replaced the file.
write_resolv_conf() {
    {
        if [ -r /etc/resolv.conf ]; then
            grep -E '^[[:space:]]*nameserver' /etc/resolv.conf |
                grep -vE '127\.0\.0\.53|::1' || true
        fi
        echo "nameserver 1.1.1.1"
        echo "nameserver 9.9.9.9"
        echo "options timeout:3 attempts:3"
    } > "$CHROOT/etc/resolv.conf"
}
write_resolv_conf

cat > "$CHROOT/etc/apt/sources.list" <<EOF
deb $MIRROR $SUITE main
deb $MIRROR $SUITE-updates main
deb $SEC_MIRROR $SUITE-security main
deb-src $MIRROR $SUITE main
deb-src $SEC_MIRROR $SUITE-security main
EOF

chroot_apt() {
    local tries=3
    until chroot "$CHROOT" env DEBIAN_FRONTEND=noninteractive "$@"; do
        tries=$((tries - 1))
        [ "$tries" -gt 0 ] || return 1
        echo "WARNING: apt failed, retrying in 5s: $*" >&2
        sleep 5
    done
}

chroot_apt apt-get update >/dev/null
chroot_apt apt-get install -y --no-install-recommends \
    build-essential ca-certificates debhelper devscripts dpkg-dev patch >/dev/null
chroot_apt apt-get build-dep -y sway >/dev/null
write_resolv_conf

cp "$PATCH" "$CHROOT/tmp/sway-moth.patch"
cp "$PATCH2" "$CHROOT/tmp/sway-moth-xkb.patch"
cat > "$CHROOT/tmp/build-sway-deb.sh" <<'EOF'
#!/bin/sh
set -e
cd /tmp
echo "== fetching sway source: resolv.conf / nsswitch / getent" >&2
cat /etc/resolv.conf >&2 || true
grep '^hosts' /etc/nsswitch.conf >&2 || true
getent hosts deb.debian.org >&2 || echo "getent hosts deb.debian.org FAILED" >&2
# The apt sandbox user cannot always resolve or write inside a bare chroot;
# run the source fetch as root, which is what the installs above fall back to.
if ! apt-get -o APT::Sandbox::User=root source sway; then
    echo "apt-get source failed, retrying in 5s" >&2
    sleep 5
    apt-get -o APT::Sandbox::User=root source sway
fi
cd sway-1.7
patch -p1 < /tmp/sway-moth.patch
patch -p1 < /tmp/sway-moth-xkb.patch
dch --newversion "1.7-6+moth2" --distribution bookworm \
    "Keep newer layer-shell surfaces on top; fix xkb_switch_layout for keyboard groups"
dpkg-buildpackage -b -us -uc -j"$(nproc)"
EOF
chmod 0755 "$CHROOT/tmp/build-sway-deb.sh"

chroot "$CHROOT" env DEBFULLNAME="MOTH OS" DEBEMAIL="qqqqr250@users.noreply.github.com" \
    /tmp/build-sway-deb.sh >&2

BUILT="$CHROOT/tmp/sway_${VERSION}_${ARCH}.deb"
if [ ! -s "$BUILT" ]; then
    echo "ERROR: sway package was not produced." >&2
    exit 1
fi
install -m 0644 "$BUILT" "$DEB"
echo "$DEB"
