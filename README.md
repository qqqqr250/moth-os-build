# OldDeb build

Live-build source for [OldDeb 12](https://github.com/qqqqr250/olddeb): the ISO
configuration, chroot hooks, package lists and the scripts that turn them into
the released images.

| | |
|---|---|
| Distribution | Debian 12 "bookworm" |
| Architectures | i386 (`linux-image-686`, non-PAE) and amd64 |
| Boot | BIOS only — syslinux/isolinux, hybrid ISO |
| Session | CLI by default; `startx` starts Xorg + the chosen desktop (default: Openbox + deshell) |
| Browser | Helium 0.22.6.1 (amd64), Firefox ESR (i386) |
| Output | live ISO, raw disk image, rootfs tarball |

## Build

On a Debian 12 or Ubuntu host:

```sh
git clone https://github.com/qqqqr250/olddeb-build
cd olddeb-build
sudo ./scripts/setup-host.sh        # once
sudo ./scripts/build.sh i386        # or amd64
sudo ./scripts/make-disk-image.sh i386
sudo ./scripts/make-rootfs.sh i386
```

Builds run in `/var/tmp/olddeb-build/<arch>` (outside the source tree, to avoid
problems with spaces in paths); the ISO lands in `out/` as
`olddeb-<dist>-<arch>-desktop.iso`. The `v12` tag is the CLI source used for the
[v12 release](https://github.com/qqqqr250/olddeb/releases/tag/v12); `v12.1` adds
the desktop to the live ISOs, `v12.2` rebuilds the raw disk images and rootfs
tarballs from the same desktop-enabled source, and `v12.3` makes Helium the
default browser on amd64 and Firefox ESR the default on i386. 12.5.0 adds a
GTK3 graphical installer to the live desktop: a wizard for the disk, account,
language, options, summary and progress, still backed by the same
`install-to-disk` engine and with the text installer on the console. 12.4.9
packages expand the OldDeb Store catalogue to 218 applications; 12.4.8
added the OldDeb Store, a GTK3 application installer with a curated
catalogue, full-archive search and an updates page; 12.4.7 added OldDeb
Settings, a small GTK3 control center for language and keyboard, appearance,
display, Wi-Fi, time zone and system information; 12.4.6
made the system fully multilingual with all Debian locales, Noto fonts and
IBus; 12.4.5 completed PCManFM with removable media, network shares, archives,
a PolicyKit agent and the XDG Places folders; 12.4.4 added GVFS so its Trash
works; 12.4.3 added PCManFM as the desktop file manager; 12.4.2 added
optional LUKS full-disk encryption to the installer and the `fetch` tool to
`olddeb-base`. `scripts/make-packages.sh` builds them for in-place
`apt upgrade`.

## Layout

```
config/
  bootloaders/isolinux/   splash-free boot menu
  hooks/live/             chroot hooks: packages, branding, live user, cleanup
  includes.chroot/        installer, wifi-connect, services, sysctl/journald,
                          deshell (vendored 0.1.1), xinitrc, launcher entries
  package-lists/          installed package set
  preseed/
packaging/
  olddeb-base/            installer, low-RAM config, branding, fetch (deb)
  olddeb-desktop/         deshell + X session (deb)
  olddeb-browser/         Helium (amd64) / Firefox ESR (i386) (deb)
  olddeb-fetch/           vendored fetch source, logo and transitional package
  olddeb-repo/            apt source + olddeb-enable-repo (deb)
scripts/
  build.sh                ISO build (live-build wrapper)
  build-fetch.sh          build the static amd64/i386 fetch binaries
  fetch-helium.sh         download/verify the pinned Helium tarball
  make-packages.sh        build the olddeb-*.deb update packages
  make-repo.sh            generate the flat apt repository
  make-disk-image.sh      MBR/ext4 image with GRUB
  make-rootfs.sh          rootfs tarball
  setup-host.sh           host dependencies
  setup-i386-sysroot.sh   i386 sysroot for the static fetch build
  test-qemu.sh            boot an artifact in QEMU
  probe.sh                package/name validation
```

## Browser

Helium is a Chromium-based browser and upstream publishes x86_64 and arm64
builds only, so there is no 32-bit package. On amd64, `build.sh` downloads the
pinned `0.22.6.1` tarball, verifies its SHA-256, and stages it under
`/opt/helium`; `/usr/bin/helium` points at the upstream wrapper. On i386 the
image installs Debian's `firefox-esr` instead. Both editions set the browser in
`/etc/xdg/mimeapps.list` and `/home/user/.config/mimeapps.list`, register it as
`x-www-browser`, and export `$BROWSER`.

The download is cached in `/var/tmp/olddeb-build/cache`, so repeated builds do
not fetch the 127 MB archive again. To bump the browser, change `VERSION` and
`SHA256` in `scripts/fetch-helium.sh` and `packaging/olddeb-browser/install-helium`.
Helium's sandbox needs unprivileged user namespaces; the amd64 image ships a
sysctl drop-in that keeps them enabled. `links2` and `w3m` remain installed for
text-only and low-RAM use.

## Desktop environments

The console (`sudo install-to-disk`) and graphical (`olddeb-installer`)
installers let you choose the desktop for the installed system. **Openbox +
deshell** is the default and is already on the medium (no network needed).
The other choices are installed from Debian during the install, so they need
Internet access in the live session and more disk space:

| Choice | Packages installed | Session command |
| --- | --- | --- |
| `deshell` | already included | Openbox + deshell |
| `xfce` | `xfce4`, terminal, notifyd, power manager, Thunar volume manager | `startxfce4` |
| `lxde` | `lxde` | `startlxde` |
| `lxqt` | `lxqt` | `startlxqt` |
| `mate` | `mate-desktop-environment-core` | `mate-session` |
| `cinnamon` | `cinnamon` | `cinnamon-session` |
| `plasma` | `kde-plasma-desktop`, `kwin-x11`, `systemsettings`, `kscreen`, `powerdevil`, `kde-config-screenlocker`, `plasma-pa` | `startplasma-x11` |
| `gnome` | `gnome-session`, `gnome-shell`, `gnome-control-center`, `nautilus`, `gnome-terminal`, `gnome-settings-daemon`, `gnome-shell-extensions` | `gnome-session` |
| `yami` (amd64 only) | `sway`, `xwayland`, portals (`wlr`/`gtk`), PipeWire, `kitty`, `network-manager` (masked), Yami runtime tools, plus Yami's official installer (GitHub release) | `sway` (Wayland) |

The installer writes `DESKTOP=<name>` to `/etc/olddeb/desktop` on the target.
`/etc/X11/xinit/xinitrc` reads that file (defaulting to `deshell` when it is
absent) and starts the matching X session, so `startx` and the tty1 autologin
both use the chosen desktop. Installs use `--no-install-recommends`, which
keeps the footprint small and avoids pulling a display manager
(lightdm/sddm/gdm3) that would replace OldDeb's tty1 autologin. If the network
or package install fails, the installer stops with an error before finishing
the install.

**Yami** is a Wayland desktop shell (https://github.com/Trendorin/yami), not
an X11 session. It is offered on amd64 only: its prebuilt binaries need
x86_64 and glibc 2.34+, and bookworm does not carry niri/xwayland-satellite or
the Rust toolchain Yami would need to build there, so OldDeb runs Yami on
`sway` instead. Selecting it installs the Debian Wayland/sway packages above,
then runs Yami's official installer as the target user (`--no-sudo`, so
OldDeb's dhcpcd networking and services stay in charge), installs the
`yami-agents` portal/D-Bus files it skips without root, adds the `cliphist`
clipboard helper as a static GitHub binary (bookworm does not package it),
and writes a minimal `~/.config/sway/config` that starts `yami-shell
autostart` with launcher, settings, lock, power, terminal and
window-management bindings plus the `wl-paste`/`cliphist` clipboard feed.
The yield is a heavier install than the X11 choices: roughly 0.7 GB of
packages and dependencies installed in total, plus about 30 MB downloaded
from GitHub during installation (Yami's release binaries and cliphist).
The tty1 autostart and manual session command for Yami is `sway`, not
`startx`; `xinitrc` prints a hint if `startx` is run for Yami. After the first
login Yami opens its first-run setup, and `yami`, `yami-shell`,
`yami-agents` and `cliphist` live in `~/.local/bin`.

## Updates

The same files are also built as Debian packages, so an installed system can
update in place instead of reinstalling:

```
https://qqqqr250.github.io/olddeb/repo
```

`build.sh` runs `make-packages.sh`, stages the matching `.deb` files in the
image, and the `0800-olddeb-packages.chroot` hook installs them. That gives the
image dpkg ownership and `/etc/apt/sources.list.d/olddeb.list`, so:

```sh
sudo apt update && sudo apt upgrade
```

updates `olddeb-base`, `olddeb-desktop`, `olddeb-browser` and `olddeb-repo`
alongside Debian. To publish a release, build the packages and regenerate the
flat repository, then copy `repo/` to `docs/repo/` in the product repository:

```sh
VERSION=12.4 ./scripts/make-packages.sh
./scripts/make-repo.sh
```

Older installs enable the repository once with `olddeb-enable-repo --install`
(from the `olddeb-repo` package, also attached to the release). The repository
is unsigned and served over HTTPS from GitHub Pages; apt trusts it explicitly.
The Helium tarball is not stored in the repository — the amd64 browser package
downloads it, with a pinned SHA-256, during installation.

## Store

`olddeb-desktop` also installs **OldDeb Store** (`olddeb-store`), a small GTK3
application installer in the launcher. It has a curated front page of 218
popular Debian applications across nine categories, search across the
configured package archive,
details with version and size, install and remove actions, and an Updates page
with per-package upgrades and Upgrade All. Package lists can be refreshed from
the toolbar.

Everything that changes the system goes through
`/usr/lib/olddeb/olddeb-store-helper` with `pkexec`, so the desktop user gets
the usual lxpolkit authentication dialog. The helper accepts only validated
package names and refuses to remove OldDeb and other core system packages;
installs and removals use `apt-get`, and the full upgrade uses `apt` so new
dependencies are pulled in. Configuration files are kept and
Debian's non-interactive frontend is used, which makes the store safe on a
live session and on an installed old PC. The store itself needs no new
dependencies beyond the desktop and PolicyKit packages.

The store can be opened on a particular page or package from a terminal:
`olddeb-store --updates`, `olddeb-store --search firefox` or
`olddeb-store firefox-esr`.

## Firewall

`olddeb-base` ships `/etc/olddeb/firewall.nft` and enables
`olddeb-firewall.service`, a default-deny inbound nftables ruleset. Loopback,
replies to outgoing connections, ICMP and DHCP client replies are allowed;
outbound traffic is unrestricted. SSH stays closed even when the service is
started — uncomment `tcp dport 22 accept` in the rules file and reload the
unit. The service is enabled during the build and loaded at boot; the postinst
never starts it, so an upgrade cannot cut an active SSH session.

## What the build changes

- Renames the kernel/initrd to `/live/vmlinuz` and `/live/initrd.img`, rewrites
  the isolinux labels, and adds `persistence` to the default command line.
- Creates an isolated empty cpio `bootlogo` archive (live-build 3.0 workaround).
- Copies hooks from `config/hooks/live/*.chroot` into `config/hooks/*.chroot`,
  since the host live-build version only honours the latter.
- Enables `dhcpcd`, `zramswap`, `earlyoom`, volatile journald, the
  default-deny `olddeb-firewall`, and the live user with passwordless sudo and
  tty1 autologin.
- Installs deshell system-wide (`/usr/lib/deshell` + `/usr/bin/deshell`) because
  the upstream installer is per-user, and ships a default
  `/etc/X11/xinit/xinitrc` that starts the installed desktop chosen at install
  time (Openbox + deshell by default, or Xfce, LXDE, LXQt, MATE, Cinnamon,
  KDE Plasma, GNOME, or Yami on amd64 via sway/Wayland). On the live medium
  the session is opt-in: `startx` on a text console (`sway` for Yami).
- Installs the `olddeb-*` update packages, so the desktop, browser and base
  files are dpkg-owned and upgrade through apt.

Disk images remove autologin, require a password for `sudo`, rewrite the MOTD
for an installed system, and regenerate SSH host keys.

## License

MIT
