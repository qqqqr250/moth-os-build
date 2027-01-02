#!/bin/bash
# Build the MOTH OS .deb packages from config/includes.chroot.
#
# The image build keeps using includes.chroot directly; these packages carry
# the same files so existing installs can update in place through apt.
# Legacy 12.x package names are built as empty transitional packages at
# 13.0.0 that depend on the new moth-* packages.
#
# Usage: ./scripts/make-packages.sh [VERSION]
set -euo pipefail

ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
VERSION="${1:-${VERSION:-13.0.0}}"
OUT="${OUT:-$ROOT/repo}"
INCLUDES="$ROOT/config/includes.chroot"
PKG="$ROOT/packaging"
STAGE="$(mktemp -d)"
trap 'rm -rf "$STAGE"' EXIT

# Never ship byte-code caches from local test runs.
find "$INCLUDES/usr/lib" -type d -name __pycache__ -prune \
    -exec rm -rf {} + 2>/dev/null || true

mkdir -p "$OUT"
# Drop previous outputs so the repo only advertises packages from this build
# (including any stale 12.x builds from before the rename).
rm -f "$OUT"/*.deb

# add PKG DIR_OR_FILE... -- copy paths from includes.chroot
add() {
    local pkg="$1"; shift
    local root="$STAGE/$pkg"
    local p
    for p in "$@"; do
        mkdir -p "$root/$(dirname "$p")"
        cp -a "$INCLUDES/$p" "$root/$p"
    done
}

# put PKG MODE SRC DEST
put() {
    local pkg="$1" mode="$2" src="$3" dest="$4"
    mkdir -p "$STAGE/$pkg/$(dirname "$dest")"
    install -m "$mode" "$src" "$STAGE/$pkg/$dest"
}

stage_common() {
    local pkg="$1"
    put "$pkg" 0644 "$PKG/moth-browser/copyright" \
        "usr/share/doc/$pkg/copyright"
}

build() {
    local pkg="$1" arch="$2" deps="$3" size="${4:-}" version="${5:-$VERSION}"
    local root="$STAGE/$pkg"
    local deb="$OUT/${pkg}_${version}_${arch}.deb"
    local spec="$PKG/$pkg"
    case "$pkg" in
        olddeb-*) spec="$PKG/legacy-${pkg#olddeb-}" ;;
    esac

    mkdir -p "$root/DEBIAN"
    # Normalise modes: the source tree is checked out group-writable and some
    # scripts are not marked executable, while the image build chmods them.
    find "$root" -type d -exec chmod 0755 {} +
    find "$root" -type f -exec chmod 0644 {} +
    local f
    for f in usr/bin/deshell usr/bin/moth-enable-repo \
             usr/bin/mothctl usr/bin/cocoon usr/bin/lamp \
             usr/bin/fetch \
             usr/lib/moth/mothctl/mothctl-amd64 \
             usr/lib/moth/mothctl/mothctl-i386 \
             usr/lib/moth/fetch/fetch-amd64 \
             usr/lib/moth/fetch/fetch-i386 \
             usr/lib/moth/install-helium \
             etc/X11/xinit/xinitrc \
             usr/lib/moth/write-live-motd \
             usr/lib/moth/migrate-olddeb-firewall \
             usr/bin/moth-language usr/bin/moth-settings \
             usr/bin/moth-installer \
             usr/lib/moth/live-installer-setup \
             usr/bin/moth-tv-kodi \
             usr/bin/moth-store usr/lib/moth/moth-store-helper \
             usr/lib/moth/moth-wifi-scan \
             usr/lib/moth/moth-wifi-connect-ui \
             usr/local/sbin/install-to-disk usr/local/sbin/wifi-connect \
             usr/local/sbin/moth-audio-init; do
        [ -f "$root/$f" ] && chmod 0755 "$root/$f"
    done

    [ -n "$size" ] || size="$(du -sk --exclude=DEBIAN "$root" | cut -f1)"

    sed -e "s|@VERSION@|$version|g" \
        -e "s|@ARCH@|$arch|g" \
        -e "s|@DEPENDS@|$deps|g" \
        -e "s|@SIZE@|$size|g" \
        "$spec/control.in" > "$root/DEBIAN/control"
    # Drop fields left blank (e.g. Depends on a dependency-free package).
    sed -i '/^[A-Za-z-]*: *$/d' "$root/DEBIAN/control"

    local script
    for script in preinst postinst prerm postrm; do
        [ -f "$spec/$script" ] &&
            install -m 0755 "$spec/$script" "$root/DEBIAN/$script"
    done

    if [ -f "$spec/conffiles" ]; then
        install -m 0644 "$spec/conffiles" "$root/DEBIAN/conffiles"
    fi

    dpkg-deb --build --root-owner-group "$root" "$deb" >/dev/null
    echo "built $deb"
}

# ---- moth-base -----------------------------------------------------------
# /etc/default/earlyoom, /etc/default/zramswap and /etc/dhcpcd.conf belong to
# other packages; moth-base's postinst edits them instead of shipping them.
add moth-base \
    etc/moth/firewall.nft \
    etc/profile.d/moth-prompt.sh \
    etc/sysctl.d/99-moth-lowram.conf \
    etc/systemd/journald.conf.d/moth.conf \
    etc/NetworkManager/conf.d/10-moth.conf \
    etc/systemd/system/moth-rfkill.service \
    etc/systemd/system/moth-audio-init.service \
    etc/systemd/system/moth-resolv.service \
    usr/lib/systemd/system/moth-firewall.service \
    usr/lib/moth/write-live-motd \
    usr/bin/moth-language \
    usr/local/sbin/install-to-disk \
    usr/local/sbin/wifi-connect \
    usr/local/sbin/moth-audio-init \
    usr/share/moth/presets \
    usr/share/doc/moth/README.md
# Ship an untouched copy of the firewall ruleset so the migration can tell
# whether /etc/moth/firewall.nft has been edited.
put moth-base 0644 "$INCLUDES/etc/moth/firewall.nft" \
    usr/share/moth/firewall.nft.default
# The 12.x conffile cleanup helper used during in-place migration.
put moth-base 0755 "$PKG/moth-base/migrate-olddeb-firewall" \
    usr/lib/moth/migrate-olddeb-firewall
# fetch lives in moth-base so a normal `apt upgrade` delivers it. Both
# static builds are shipped and usr/bin/fetch selects the matching one.
BINOUT="$ROOT/.cache/fetch" "$ROOT/scripts/build-fetch.sh"
put moth-base 0755 "$PKG/moth-base/fetch" usr/bin/fetch
put moth-base 0755 "$ROOT/.cache/fetch/fetch-amd64" \
    usr/lib/moth/fetch/fetch-amd64
put moth-base 0755 "$ROOT/.cache/fetch/fetch-i386" \
    usr/lib/moth/fetch/fetch-i386
# mothctl (the control center) follows the same pattern: static Rust builds
# for both architectures in an Architecture: all package, selected at run time.
MOTH_VERSION="$VERSION" BINOUT="$ROOT/.cache/mothctl-tool" \
    "$ROOT/scripts/build-mothctl.sh"
put moth-base 0755 "$PKG/moth-base/mothctl" usr/bin/mothctl
put moth-base 0755 "$PKG/moth-base/cocoon" usr/bin/cocoon
put moth-base 0755 "$PKG/moth-base/lamp" usr/bin/lamp
put moth-base 0755 "$ROOT/.cache/mothctl-tool/mothctl-amd64" \
    usr/lib/moth/mothctl/mothctl-amd64
put moth-base 0755 "$ROOT/.cache/mothctl-tool/mothctl-i386" \
    usr/lib/moth/mothctl/mothctl-i386
put moth-base 0644 "$PKG/moth-fetch/moth-logo.txt" etc/fetch/logo.txt
put moth-base 0644 "$PKG/moth-fetch/upstream/LICENSE" \
    usr/share/doc/moth-base/fetch/LICENSE
put moth-base 0644 "$PKG/moth-fetch/upstream/README.md" \
    usr/share/doc/moth-base/fetch/README.md
stage_common moth-base
build moth-base all \
    "zram-tools, earlyoom, network-manager, dhcpcd-base, nftables, systemd, ca-certificates, whiptail, locales-all, parted, e2fsprogs, util-linux"

# ---- moth-desktop --------------------------------------------------------
add moth-desktop \
    etc/profile.d/moth-desktop-autostart.sh \
    etc/xdg/moth/openbox \
    usr/share/themes/MOTH \
    usr/bin/deshell \
    usr/lib/deshell \
    usr/bin/moth-settings \
    usr/lib/moth/moth_settings \
    usr/bin/moth-installer \
    usr/lib/moth/moth_installer \
    usr/lib/moth/live-installer-setup \
    usr/bin/moth-store \
    usr/lib/moth/moth_store \
    usr/lib/moth/moth-store-helper \
    usr/lib/moth/moth-wifi-scan \
    usr/lib/moth/moth-wifi-connect-ui \
    usr/share/applications/deshell.desktop \
    usr/share/applications/moth-terminal.desktop \
    usr/share/applications/moth-settings.desktop \
    usr/share/applications/moth-store.desktop \
    usr/share/applications/moth-manual.desktop \
    usr/share/applications/moth-links2.desktop \
    usr/share/applications/moth-w3m.desktop \
    usr/share/icons/hicolor/48x48/apps/moth-installer.png \
    usr/share/icons/hicolor/48x48/apps/moth-settings.png \
    usr/share/icons/hicolor/48x48/apps/moth-store.png \
    usr/share/icons/hicolor/256x256/apps/moth-installer.png \
    usr/share/icons/hicolor/256x256/apps/moth-settings.png \
    usr/share/icons/hicolor/256x256/apps/moth-store.png \
    usr/share/doc/deshell
stage_common moth-desktop
# /etc/X11/xinit/xinitrc belongs to xinit; ship ours aside and install it in
# postinst, so dpkg does not refuse to overwrite another package's conffile.
# This must be staged before build: the desktop package carries the file.
put moth-desktop 0644 "$INCLUDES/etc/X11/xinit/xinitrc" \
    usr/share/moth/xinitrc
build moth-desktop all \
    "xserver-xorg, xserver-xorg-legacy, xinit, x11-xserver-utils, x11-utils, xterm, links2, w3m, less, openbox, menu, desktop-file-utils, adwaita-icon-theme, librsvg2-common, fonts-dejavu-core, fonts-noto-core, fonts-noto-ui-core, fonts-noto-cjk, fonts-noto-color-emoji, fonts-noto-mono, xfonts-base, libgl1-mesa-dri, pulseaudio, pulseaudio-utils, pavucontrol, alsa-utils, alsa-ucm-conf, libasound2-plugins, dbus-user-session, python3-gi, python3-cairo, python3-gi-cairo, gir1.2-gtk-3.0, gir1.2-wnck-3.0, gir1.2-pango-1.0, locales-all, ibus, ibus-gtk, ibus-gtk3, ibus-m17n, ibus-libpinyin, ibus-anthy, ibus-hangul, ibus-table, im-config, xdg-utils, pcmanfm, gvfs, gvfs-backends, gvfs-fuse, lxpolkit, policykit-1, xarchiver, p7zip-full, xdg-user-dirs, systemd-timesyncd, libxss1"

# ---- moth-browser (amd64: Helium, i386: Firefox ESR) ---------------------
add moth-browser usr/bin/helium
put moth-browser 0755 "$PKG/moth-browser/install-helium" \
    usr/lib/moth/install-helium
stage_common moth-browser
# Installed-Size includes the downloaded Helium tree so apt can check disk
# space before the postinst fetches it (~410 MB).
build moth-browser amd64 \
    "fonts-noto-mono, libatomic1, libnspr4, libnss3, libasound2, libatk1.0-0, libatk-bridge2.0-0, libcups2, libgbm1, libxkbcommon0, libatspi2.0-0, libavahi-client3, libgnutls30, libvulkan1, libxcomposite1, libxdamage1, libxfixes3, libxrandr2, libxshmfence1, libxcb-dri3-0, xdg-utils, curl, xz-utils" \
    420000

# Replace the amd64-only staging with the i386 payload.
rm -rf "$STAGE/moth-browser"
stage_common moth-browser
build moth-browser i386 "firefox-esr, xdg-utils"

# ---- moth-keyring --------------------------------------------------------
put moth-keyring 0644 "$PKG/moth-keyring/moth-archive-keyring.gpg" \
    usr/share/keyrings/moth-archive-keyring.gpg
stage_common moth-keyring
build moth-keyring all ""

# ---- moth-repo -----------------------------------------------------------
put moth-repo 0644 "$PKG/moth-repo/moth.list" \
    etc/apt/sources.list.d/moth.list
put moth-repo 0755 "$PKG/moth-repo/moth-enable-repo" \
    usr/bin/moth-enable-repo
put moth-repo 0644 "$PKG/moth-repo/README.md" \
    usr/share/doc/moth-repo/README.md
stage_common moth-repo
build moth-repo all "apt, ca-certificates, moth-keyring (>= $VERSION)"

# ---- moth-lamp / moth-desk (scenario metapackages) -----------------------
stage_common moth-lamp
build moth-lamp all "moth-base (>= $VERSION)"
stage_common moth-desk
build moth-desk all \
    "moth-base (>= $VERSION), moth-desktop (>= $VERSION), moth-browser (>= $VERSION)"

# ---- moth-tv (amd64 TV media-center edition) -----------------------------
# Kodi 20 from bookworm plus CEC, infrared remote and controller support. The
# browser stays optional (moth-tv does not depend on moth-browser); the TV ISO
# carries this package and the Kodi stack, and the installer offers it as the
# amd64-only "tv" desktop choice.
add moth-tv \
    usr/bin/moth-tv-kodi \
    usr/share/moth/tv
stage_common moth-tv
build moth-tv amd64 \
    "moth-base (>= $VERSION), moth-desktop (>= $VERSION), kodi (>= 2:20.0), kodi-pvr-iptvsimple, kodi-inputstream-adaptive, kodi-inputstream-rtmp, kodi-inputstream-ffmpegdirect, kodi-peripheral-joystick, kodi-visualization-spectrum, libcec6, cec-utils, ir-keytable, lirc, lirc-x, evtest, joystick"

# ---- legacy 12.x transitional package names ------------------------------
# Empty packages at 13.0.0 so `apt upgrade` moves from the 12.x package names
# to moth-*. The package names themselves cannot change: apt recognizes the
# upgrade through them.
build olddeb-base all "moth-base (>= $VERSION)"
build olddeb-desktop all "moth-desktop (>= $VERSION)"
build olddeb-browser all "moth-browser (>= $VERSION)"
build olddeb-repo all "moth-repo (>= $VERSION)"
build olddeb-fetch all "moth-base (>= $VERSION)"

echo
echo "Packages in $OUT"
ls -lh "$OUT"
