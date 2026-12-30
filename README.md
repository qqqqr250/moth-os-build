# MOTH OS build

Live-build source for **MOTH OS 13 (飞蛾系统)**, the continuation of the MOTH OS 12.x series:
the ISO configuration, chroot hooks, package lists and the scripts that turn
them into the released images.

- Product repository: <https://github.com/qqqqr250/moth-os>
- Documentation: <https://qqqqr250.github.io/moth-os/>

| | |
|---|---|
| Distribution | Debian 12 "bookworm" |
| Version | 13 (repository package set 13.0.4; upgrades in place from the 12.x series) |
| Architectures | i386 (`linux-image-686`, non-PAE) and amd64; MOTH OS TV is amd64-only |
| Boot | BIOS (isolinux) + UEFI with Secure Boot on amd64 (shim + signed GRUB); i386 is BIOS-only |
| Session | CLI by default; `startx` starts Xorg + the chosen desktop (default: Openbox + deshell); the TV ISO auto-starts Kodi |
| Browser | Helium 0.22.6.1 (amd64), Firefox ESR (i386) |
| Output | live ISO (desktop + amd64 TV), raw disk image, rootfs tarball |

## What MOTH OS 13 changes

- **Unified "moth" look and naming.** Night/charcoal palette with moon-white
  text and a fluorescent amber lamp accent; new MOTH logo; the console prompt,
  MOTD, launcher, palette, boot menu and GRUB say MOTH OS 13. Internal paths
  become `/etc/moth`, `/usr/lib/moth`, `/usr/share/moth`; packages, commands,
  desktop entries, icons, services and Python modules are `moth*`.
- **Dim / Low-Power mode.** Panel `dim` pill (`#panel.dim` styles), launcher
  `>dim`, or `mothctl dim on|off|toggle|status`; one per-user flag at
  `~/.config/moth/dim`. Slows the memory indicator's `/proc` polling and
  dims the panel.
- **Glow command palette.** `Super+Space` launcher, type `>`; commands now
  take arguments: `>ssh 30m` (temporary tcp/22), `>ssh off`, `>dim on`,
  `>cocoon init`, `>lamp --dry-run`, plus `>wifi`, `>ram`, `>status`,
  `>firewall`, `>persist`, `>presets`.
- **Control center `mothctl`** (static Rust, amd64 + i386): new `cocoon`
  (grow live persistence, alias of `persist-setup`), `lamp` (apply the `lan`
  preset), `dim`; `ssh on [--temp <duration>]`; `/usr/bin/cocoon` and
  `/usr/bin/lamp` wrappers.
- **Signed APT repository + keyring package.** `moth-keyring` carries
  `/usr/share/keyrings/moth-archive-keyring.gpg`; `moth-repo` depends on it and
  installs `/etc/apt/sources.list.d/moth.list` pointing at
  `https://qqqqr250.github.io/moth-os/repo`. The archive signing key and its
  fingerprint are unchanged, and the legacy 12.x mirror URL
  `https://qqqqr250.github.io/olddeb/repo` stays available, so systems from the
  12.x series verify the new release and upgrade in place.
- **Scenario metapackages and migration.** `moth-base`, `moth-desktop`,
  `moth-browser`, `moth-keyring`, `moth-repo`, `moth-lamp`, `moth-desk`;
  empty transitional packages keep the 12.x package names installable and
  depend on the new packages, and `moth-base`/`moth-repo` postinsts migrate
  state from the 12.x paths and the old apt source/keyring.
- **MOTH OS TV edition (amd64 only).** A dedicated `moth-13-amd64-tv.iso`
  live media-center image and a `tv` desktop choice in both installers: Kodi
  20 (`2:20.1+dfsg-1`) with a MOTH splash, auto-start on tty1, and exit to the
  Openbox + deshell desktop with a terminal. It includes IPTV Simple Client,
  the Adaptive/RTMP/FFmpegDirect inputstream addons, HDMI-CEC (`libcec6`,
  `cec-utils`), infrared remotes (`ir-keytable`, `lirc`, `lirc-x`, `evtest`)
  and controllers (`kodi-peripheral-joystick`, `joystick`). The `moth-tv`
  metapackage (amd64) carries the same stack for normal amd64 images; the TV
  ISO preinstalls it for offline installs.

## Build

On a Debian 12 or Ubuntu host:

```sh
git clone https://github.com/qqqqr250/moth-os-build
cd moth-os-build
sudo ./scripts/setup-host.sh        # once
sudo ./scripts/build.sh i386        # or amd64, or amd64-tv
sudo ./scripts/make-disk-image.sh i386
sudo ./scripts/make-rootfs.sh i386
```

Builds run in `/var/tmp/moth-build/<target>` (outside the source tree, to
avoid problems with spaces in paths); the ISO lands in `out/` as
`moth-13-<arch>-desktop.iso`. The amd64 TV build
(`sudo ./scripts/build.sh amd64-tv`) uses its own build directory
`/var/tmp/moth-build/amd64-tv` and writes `out/moth-13-amd64-tv.iso` (plus
`.sha256` and `-packages.txt`); it is ISO-only (no TV disk image/rootfs). The
disk image is `out/moth-13-<arch>.img.zst` and the rootfs tarball
`out/moth-13-<arch>-rootfs.tar.zst`.

The 12.x series (releases `v12` … `v12.5.0`) built the CLI source,
then the desktop, Helium/Firefox ESR browsers, PCManFM, languages/IBus,
Settings, the Store, the GTK installer, low-RAM tuning, the control
center, presets, the deshell memory indicator + launcher palette + offline
mode, and the signed repository. MOTH OS 13.0.0 carries all of it forward
under the new names and adds the features above.

## Layout

```
config/
  bootloaders/isolinux/   splash-free boot menu ("MOTH OS 13")
  hooks/live/             chroot hooks: packages, branding, live user, cleanup,
                          0750-tv-packages.chroot (TV build only: Kodi stack)
  includes.chroot/        installer, wifi-connect, services, sysctl/journald,
                          deshell (vendored 0.1.1 + local additions), xinitrc,
                          MOTH TV wrapper/splash/launcher, launcher entries,
                          presets, MOTH prompt
  package-lists/          installed package set
  preseed/
packaging/
  moth-base/              installer, low-RAM config, branding, fetch, mothctl,
                          cocoon/lamp wrappers (deb)
  moth-desktop/           deshell + X session (deb)
  moth-browser/           Helium (amd64) / Firefox ESR (i386) (deb)
  moth-keyring/           archive signing keyring (deb)
  moth-repo/              signed apt source + enable helper (deb)
  moth-lamp/              low-power lamp scenario metapackage
  moth-desk/              base + desktop + browser scenario metapackage
  moth-tv/                amd64 Kodi media-center metapackage (TV edition)
  moth-fetch/             vendored fetch source and logo
  legacy-*/               empty transitional packages (13.0.0) -> moth-*
scripts/
  build.sh                ISO build (live-build wrapper + UEFI hybrid ISO)
  build-fetch.sh          build the static amd64/i386 fetch binaries
  build-mothctl.sh        build the static amd64/i386 mothctl control center
  fetch-helium.sh         download/verify the pinned Helium tarball
  make-efi-image.sh       FAT ESP image with shim + signed GRUB for the ISO
  make-packages.sh        build the moth-*.deb (and legacy transitional packages)
  make-repo.sh            generate and sign the flat apt repository
  make-disk-image.sh      MBR/ext4 image with GRUB (amd64: + ESP + UEFI GRUB)
  make-rootfs.sh          rootfs tarball
  setup-host.sh           host dependencies (including gnupg and rustup/musl)
  setup-i386-sysroot.sh   i386 sysroot for the static fetch build
  test-qemu.sh            boot an artifact in QEMU (BIOS, UEFI, Secure Boot)
tools/
  mothctl/                Rust source of the mothctl control center (std only)
```

## UEFI and Secure Boot

The **amd64** edition boots on BIOS and on UEFI firmware, with Secure Boot
enabled or disabled. The **i386** edition stays BIOS-only: Debian ships no
Microsoft-signed 32-bit shim, so Secure Boot is not possible there.

The Secure Boot chain is entirely Debian's, nothing is self-signed:

```
UEFI firmware -> shim (shim-signed, signed by Microsoft UEFI CA)
              -> GRUB (grub-efi-amd64-signed, signed by Debian)
              -> Linux kernel + modules (Debian-signed linux-image-amd64)
              -> live squashfs / installed root filesystem
```

- **Live ISO**: `scripts/build.sh amd64` installs `shim-signed`,
  `grub-efi-amd64-signed`, `grub-efi-amd64-bin`, `efibootmgr` and `mokutil`
  into the chroot, builds a 20 MiB FAT ESP image with
  `scripts/make-efi-image.sh` (`/EFI/BOOT/BOOTX64.EFI` = shim,
  `/EFI/BOOT/grubx64.efi` = signed GRUB, `/EFI/debian/grub.cfg` = GRUB menu;
  the menu mirrors the isolinux Live / failsafe / serial entries. Because
  Debian's signed GRUB resolves its `/EFI/debian` prefix against the device
  it was loaded from, and an El Torito boot does not expose the ESP image as
  a filesystem, the menu is also placed on the ISO9660 root at
  `/EFI/debian/grub.cfg`, `/EFI/BOOT/grub.cfg` and `/boot/grub/grub.cfg`
  (the last one is where GRUB's embedded early config falls back after
  `search --file /.disk/info`). The build repacks
  the binary tree with xorriso as a hybrid ISO: isolinux for BIOS plus the ESP
  as an El Torito EFI image that is also listed as an MBR 0xEF / GPT
  partition, so both `-cdrom` and a `dd`'ed USB stick boot on UEFI. The build
  fails if either boot image is missing from the finished ISO
  (`xorriso -indev ... -report_el_torito plain`).
- **Disk image** (`make-disk-image.sh amd64`): partition 1 is a 256 MiB FAT32
  ESP, partition 2 the ext4 root. GRUB is installed for `i386-pc` (BIOS) and
  for `x86_64-efi` with `--uefi-secure-boot`; the ESP gets `EFI/BOOT/BOOTX64.EFI`
  (removable fallback), `EFI/debian/*` (the hard-coded prefix of Debian's
  signed GRUB) and an `EFI/moth` copy, each with a small `grub.cfg` stub that
  searches the root filesystem by UUID and chains to `/boot/grub/grub.cfg`.
- **Installer** (`install-to-disk`): detects UEFI via `/sys/firmware/efi`. On
  UEFI it partitions GPT (ESP 512 MiB; with LUKS also a 512 MiB `/boot`, then
  the encrypted root), installs shim + signed GRUB with
  `grub-install --target=x86_64-efi --uefi-secure-boot --force-extra-removable`
  (falls back to `--no-nvram` when the live session cannot write firmware boot
  variables) and writes the same stub. On BIOS it keeps the existing MBR +
  `grub-pc` layout. Booted from the i386 edition in UEFI mode the installer
  stops with a clear message.
- **Testing**: `sudo ./scripts/test-qemu.sh amd64 1024 --uefi` (OVMF, Secure
  Boot off), `... --secureboot` (OVMF Secure Boot with Microsoft keys
  enrolled), optionally with `--disk` to boot the raw disk image instead of
  the ISO. `setup-host.sh` installs `ovmf` and `sbsigntool`.

Third-party out-of-tree kernel modules are not signed by Debian and will be
refused under Secure Boot unless their key is enrolled with `mokutil`. The
in-tree modules MOTH OS uses (zram, filesystems, network drivers, etc.) are
signed with the kernel.

## Browser

Helium is a Chromium-based browser and upstream publishes x86_64 and arm64
builds only, so there is no 32-bit package. On amd64, `build.sh` downloads the
pinned `0.22.6.1` tarball, verifies its SHA-256, and stages it under
`/opt/helium`; `/usr/bin/helium` points at the upstream wrapper. On i386 the
image installs Debian's `firefox-esr` instead. Both editions set the browser in
`/etc/xdg/mimeapps.list` and `/home/user/.config/mimeapps.list`, register it as
`x-www-browser`, and export `$BROWSER`.

The download is cached in `/var/tmp/moth-build/cache`, so repeated builds do
not fetch the 127 MB archive again. To bump the browser, change `VERSION` and
`SHA256` in `scripts/fetch-helium.sh` and `packaging/moth-browser/install-helium`.
Helium's sandbox needs unprivileged user namespaces; the amd64 image ships a
sysctl drop-in (`/etc/sysctl.d/90-moth-userns.conf`) that keeps them enabled.
`links2` and `w3m` remain installed for text-only and low-RAM use.

## Desktop environments

The console (`sudo install-to-disk`) and graphical (`moth-installer`)
installers let you choose the desktop for the installed system. **Openbox +
deshell** is the default and is already on the medium (no network needed).
The dedicated amd64 TV ISO also carries **MOTH OS TV (Kodi)** (`tv`) and
preselects it; normal media install the other choices from Debian (and
`moth-tv` from the MOTH OS repository for `tv`) during the install, so they
need Internet access in the live session and more disk space:

| Choice | Packages installed | Session command |
| --- | --- | --- |
| `deshell` | already included | Openbox + deshell |
| `xfce` | `xfce4`, terminal, notifyd, power manager, Thunar volume manager | `startxfce4` |
| `lxde` | `lxde` | `startlxde` |
| `lxqt` | `lxqt` | `startlxqt` |
| `mate` | `mate-desktop-environment-core` | `mate-session` |
| `cinnamon` | `cinnamon` | `cinnamon-session` |
| `budgie` | `budgie-desktop`, `budgie-desktop-view` | `budgie-desktop` |
| `ukui` | `ukui-session-manager`, `ukui-control-center`, `ukui-panel`, `ukui-menu`, `ukui-polkit`, `ukui-screensaver`, `ukui-settings-daemon`, `ukui-window-switch`, `ukui-notification-daemon`, `ukui-sidebar`, `ukui-media`, `ukui-power-manager`, `ukui-system-monitor`, `ukui-desktopserver`, `ukui-themes`, `ukwm`, `peony` | `ukui-session` |
| `plasma` | `kde-plasma-desktop`, `kwin-x11`, `systemsettings`, `kscreen`, `powerdevil`, `kde-config-screenlocker`, `plasma-pa` | `startplasma-x11` |
| `gnome` | `gnome-session`, `gnome-shell`, `gnome-control-center`, `nautilus`, `gnome-terminal`, `gnome-settings-daemon`, `gnome-shell-extensions` | `gnome-session` |
| `enlightenment` | `enlightenment` | `enlightenment_start` |
| `sugar` | `sugar-session`, `sugar-themes`, `sugar-icon-theme`, Sugar activities (`browse`, `calculate`, `chat`, `imageviewer`, `jukebox`, `log`, `memorize`, `pippy`, `read`, `terminal`, `write`) | `sugar` |
| `wmaker` | `wmaker`, `wmaker-utils`, `gnustep` | `wmaker` |
| `yami` (amd64 only) | `sway`, `xwayland`, portals (`wlr`/`gtk`), PipeWire, `kitty`, `network-manager`, Yami runtime tools, plus Yami's official installer (GitHub release) | `sway` (Wayland) |
| `tv` (amd64 only) | `moth-tv`: Kodi 20, `kodi-pvr-iptvsimple`, inputstream Adaptive/RTMP/FFmpegDirect, `kodi-peripheral-joystick`, `kodi-visualization-spectrum`, `libcec6`, `cec-utils`, `ir-keytable`, `lirc`, `lirc-x`, `evtest`, `joystick` — included on the TV ISO, otherwise from the MOTH OS repo + Debian | Openbox + deshell with Kodi (`moth-tv-kodi`) on top |

These are all the desktop environments from the wider Linux landscape that
Debian 12 "bookworm" packages; MOTH OS only offers what its Debian archive can
install. The remaining entries are not in bookworm and therefore cannot be
chosen: Pantheon, Deepin/DDE (only Deepin applications are packaged),
Unity/UnityX, Moksha, COSMIC, Corten Desktop, Flame WM, Feather DE, Ferron,
Ratspace, Vetrune, Lumina, PaperDE, Orbitiny, theDesk, Cutefish (only
`cutefish-core` is packaged), SonicDE, ROX Desktop (only `rox-filer`), UDE,
Equinox/EDE, MAXX Interactive Desktop, Trinity/TDE, CDE, NsCDE and Étoilé
(GNUstep + Window Maker is the `wmaker` choice).

The installer writes `DESKTOP=<name>` to `/etc/moth/desktop` on the target
(`moth-base`'s postinst migrates the desktop choice from the 12.x state
directory).
`/etc/X11/xinit/xinitrc` reads that file (defaulting to `deshell` when it is
absent) and starts the matching X session, so `startx` and the tty1 autologin
both use the chosen desktop. Installs use `--no-install-recommends`, which
keeps the footprint small and avoids pulling a display manager
(lightdm/sddm/gdm3) that would replace MOTH OS's tty1 autologin. If the network
or package install fails, the installer stops with an error before finishing
the install.

**Yami** is a Wayland desktop shell (https://github.com/Trendorin/yami), not
an X11 session. It is offered on amd64 only: its prebuilt binaries need
x86_64 and glibc 2.34+, and bookworm does not carry niri/xwayland-satellite or
the Rust toolchain Yami would need to build there, so MOTH OS runs Yami on
`sway` instead. Selecting it installs the Debian Wayland/sway packages above,
then runs Yami's official installer as the target user (`--no-sudo`, so
MOTH OS's NetworkManager networking and services stay in charge), installs the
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
i386 media hide and reject the `yami` choice in both installers.

## MOTH OS TV edition (amd64)

`sudo ./scripts/build.sh amd64-tv` builds the dedicated TV image
`out/moth-13-amd64-tv.iso` (with the same `MOTH_13` volume label and BIOS +
UEFI/Secure Boot boot paths as the normal amd64 ISO; only the menu wording and
ISO application name say MOTH OS TV). The TV-only hook
`0750-tv-packages.chroot` installs Kodi and the remote stack from Debian with
`--no-install-recommends` before `0800-moth-packages.chroot` installs the
locally built `moth-tv` package. Normal images exclude `moth-tv_*.deb` from
the staged debs and strip the TV session files and Openbox menu entry, so
their squashfs stays free of the Kodi stack and unowned TV leftovers. The TV
build skips Helium (`fetch-helium.sh` and `0700-browser.chroot`) and excludes
`moth-browser`, `moth-desk` and `olddeb-browser` from its staged debs, so the
TV ISO is browser-free; links2/w3m stay available and `moth-browser` can be
installed later from the repository.

- **Live auto-start.** The TV image ships `DESKTOP=tv` in `/etc/moth/desktop`
  and the marker `/etc/moth/live-tv`. `moth-desktop-autostart.sh` starts
  `startx` on tty1 when `/etc/moth/installed` or `/etc/moth/live-tv` exists;
  normal live media have neither and stay on the console. The report's MOTD
  shows the TV edition and `write-live-motd` writes TV-specific instructions.
- **Session.** `xinitrc`'s `tv` branch starts Openbox with the MOTH config
  (and deshell underneath) and runs `moth-tv-kodi`, which seeds the MOTH Kodi
  splash at `~/.kodi/media/splash.jpg` on first run and runs
  `kodi --fullscreen`. Exiting Kodi lands on the running Openbox + deshell
  desktop with a terminal; Kodi can be relaunched from the launcher, the
  Openbox menu entry **MOTH TV (Kodi)**, or `moth-tv-kodi`. Logging out of
  deshell returns to tty1; Ctrl+Alt+F2 gives a console.
- **Install.** Both installers offer `tv` on amd64 only and preselect it on
  the TV ISO. `install_desktop_environment` detects that the target already
  has Kodi, `moth-tv-kodi` and `moth-tv` installed and skips apt, so a TV
  install from the TV ISO works offline. On a normal amd64 ISO it installs
  `moth-tv` from the MOTH OS apt repository (which pulls Kodi and the stack
  from Debian), so it needs Internet access. The installer removes
  `/etc/moth/live-tv` from the target and writes `DESKTOP=tv`; it verifies
  `kodi`, `moth-tv-kodi` and the launcher entry are present.
- **Branding.** MOTH splash `/usr/share/moth/tv/kodi/media/splash.jpg`
  (1920x1080) and icon `/usr/share/moth/tv/moth-tv.png` (256x256), plus the
  `MOTH TV (Kodi)` desktop entry copied to
  `/usr/share/applications/moth-tv-kodi.desktop` by the `moth-tv` postinst.
  Kodi's `CUtil::GetSplashPath()` checks `special://home/media/splash.jpg`
  first, so the seeded copy is what Kodi displays at startup.
- **Hardware notes.** CEC: Kodi's built-in libcec adapter support, plus
  `cec-client` from `cec-utils`. IR: kernel rc-core remotes through
  `ir-keytable` (`/etc/rc_maps.cfg`, `ir-keytable -t`) or `lirc`/`lirc-x`
  (`lircd`, `irw`, `irxevent`); `evtest` inspects input events. Gamepads:
  `kodi-peripheral-joystick` + `joystick`. Streaming: IPTV Simple Client
  (`kodi-pvr-iptvsimple`) for M3U/EPG, plus Adaptive, RTMP and FFmpegDirect
  inputstream addons; Android TV/DRM streaming apps are not included.

Yami installs get a patched Debian `sway` package (`1.7-6+moth1`): stock
bookworm sway 1.7 stacks the oldest layer-shell surface on top, which draws
Yami's dim layer over its wizard and settings dialogs and swallows their mouse
clicks. Yami's optional "login screen" module (`yami-greet`) draws inside niri,
which bookworm does not ship; MOTH OS masks `greetd.service` so toggling that
module cannot replace the tty1 autologin with a text greeter. Keep MOTH OS's
tty1 login/autologin. The Yami wizard is also keyboard-navigable: Tab and
Shift+Tab move between steps, Enter advances or confirms, and Esc asks before
leaving.

## Updates and migration

The same files are also built as Debian packages, so an installed system can
update in place instead of reinstalling:

```
https://qqqqr250.github.io/moth-os/repo
```

`build.sh` runs `make-packages.sh`, stages the matching `.deb` files in the
image (`/var/cache/moth-debs`), and the `0800-moth-packages.chroot` hook
installs them. That gives the image dpkg ownership and
`/etc/apt/sources.list.d/moth.list`, so:

```sh
sudo apt update && sudo apt upgrade
```

updates the `moth-*` packages alongside Debian. The repository is published at
`https://qqqqr250.github.io/moth-os/repo` (GitHub Pages from `docs/` in
`qqqqr250/moth-os`). To publish a release, build the packages and regenerate
the flat repository:

```sh
VERSION=13.0.1 ./scripts/make-packages.sh
./scripts/make-repo.sh
```

Then copy `repo/` to `docs/repo/` in `qqqqr250/moth-os` **and** to `docs/repo/`
in the legacy mirror repository `qqqqr250/olddeb`. The mirror keeps the old
`https://qqqqr250.github.io/olddeb/repo` URL working, so systems from the 12.x
series with their existing apt source receive the transitional packages; its
`docs/index.html` is only a redirect to the new site.

The `Build MOTH OS images` workflow does the `qqqqr250/moth-os` half
automatically: on a full build (`arch=all`, `skip_disk=false`) the amd64 job
runs `make-repo.sh` and commits `docs/repo` to `moth-os` main, as long as the
archive signing key is available to the runner. To republish packages without
rebuilding the ISOs, run the separate `Publish apt repository` workflow
(`version=13.0.1`): it builds the packages, signs the repository and commits
`docs/repo` in about ten minutes. Configure the key once in
`qqqqr250/moth-os` → Settings → Secrets and variables → Actions:

- `MOTH_GPG_KEY`: the ASCII-armored **private** key of the archive signing key
  (`gpg --armor --export-secret-keys 54A958D0051A5060`); a key id or
  fingerprint also works for local runs
- `MOTH_GPG_PASSPHRASE`: only when the key has a passphrase (`make-repo.sh`
  uses loopback pinentry)

Without `MOTH_GPG_KEY` the publish step in `Build MOTH OS images` is skipped
with a notice, and `Publish apt repository` fails with a clear error. The
`qqqqr250/olddeb` mirror is a separate repository and is not pushed by the
workflows (the default token only writes to `moth-os`); sync it by hand or add
a token with access to both.

Remember to raise `VERSION` (for example `13.0.1`) when republishing: systems
installed from an ISO already have the same `moth-*` version and apt only
upgrades to a higher one.

Package map:

| Package | Arch | Contents / role |
|---|---|---|
| `moth-base` | all | firewall, low-RAM config, prompt, installer, Wi-Fi helper, presets, `moth-language`, `fetch` (static amd64+i386), `mothctl` + `cocoon`/`lamp` wrappers |
| `moth-desktop` | all | deshell, MOTH Settings, Store, installer wizard, xinitrc, launcher entries, icons |
| `moth-browser` | amd64, i386 | Helium (amd64) / Firefox ESR (i386) plus MIME defaults |
| `moth-keyring` | all | `/usr/share/keyrings/moth-archive-keyring.gpg` |
| `moth-repo` | all | `moth.list`, `moth-enable-repo`; depends on `moth-keyring` |
| `moth-lamp` | all | low-power scenario metapackage (`moth-base`) |
| `moth-desk` | all | desktop scenario metapackage (`moth-base` + `moth-desktop` + `moth-browser`) |
| `moth-tv` | amd64 | TV media-center metapackage: `moth-base` + `moth-desktop` + Kodi 20, IPTV/inputstream, CEC, IR, joystick stack (no browser) |
| legacy 12.x transitional packages | all | empty packages that keep the previous package names installable and depend on the matching `moth-*` package |

Upgrading from the 12.x series: the new packages use `Breaks`/`Replaces` on
the legacy package names below 13.0.0, and the transitional packages keep
those names installable. `moth-base`'s postinst copies the 12.x state files
(`firewall.allowed`, `firewall.nft`, `desktop`, `installed`) into `/etc/moth`
(existing `/etc/moth` files win), and `moth-repo`'s postinst removes the old
apt source list and archive keyring from `/etc/apt/sources.list.d` and
`/usr/share/keyrings`. Older installs without the repository can install the
transitional repository package from the release (it pulls in `moth-repo` and
`moth-keyring`) and run `sudo moth-enable-repo --install` once.

### Signed repository

`make-repo.sh` signs `Release` with the archive key and writes both
`Release.gpg` and `InRelease`. It also copies the public keyring (and ASCII
armored `.asc`) next to `Release` as `moth-archive-keyring.gpg`/`.asc` and
checks `InRelease` with `gpgv` against
`packaging/moth-keyring/moth-archive-keyring.gpg`:

```
Archive signing key fingerprint:
DC18 1961 AEEF C176 D809  917A 54A9 58D0 051A 5060
```

- The key identity and fingerprint are **unchanged** from the 12.x series; do
  not regenerate the key casually, or existing installs stop trusting the repo.
- `moth-keyring` installs the keyring at
  `/usr/share/keyrings/moth-archive-keyring.gpg`; `moth.list` and
  `moth-enable-repo` use
  `deb [signed-by=/usr/share/keyrings/moth-archive-keyring.gpg] ...`.
- `make-repo.sh` uses `MOTH_GPG_KEY` (or the legacy `OLDEB_GPG_KEY`) if set,
  otherwise the secret key with the user id above. If the keyring is present
  but no secret key is found it fails; `MOTH_SKIP_SIGN=1` writes an unsigned
  test repository instead.
- The private key is never committed. Keep the offline backup safe and import
  it into the keyring of the user that runs `make-repo.sh` (the build
  instructions use `sudo`, which reads `/root/.gnupg`; either import it there
  or run with `sudo -E GNUPGHOME="$HOME/.gnupg"`).

The Helium tarball is not stored in the repository - the amd64 browser package
downloads it, with a pinned SHA-256, during installation.

## Store

`moth-desktop` also installs **MOTH Store** (`moth-store`), a small GTK3
application installer in the launcher. It has a curated front page of 218
popular Debian applications across nine categories, search across the
configured package archive, details with version and size, install and remove
actions, and an Updates page with per-package upgrades and Upgrade All.
Package lists can be refreshed from the toolbar.

Everything that changes the system goes through
`/usr/lib/moth/moth-store-helper` with `pkexec`, so the desktop user gets
the usual lxpolkit authentication dialog. The helper accepts only validated
package names and refuses to remove MOTH OS and other core system packages;
installs and removals use `apt-get`, and the full upgrade uses `apt` so new
dependencies are pulled in. Configuration files are kept and Debian's
non-interactive frontend is used, which makes the store safe on a live session
and on an installed old PC. The store itself needs no new dependencies beyond
the desktop and PolicyKit packages.

The store can be opened on a particular page or package from a terminal:
`moth-store --updates`, `moth-store --search firefox` or
`moth-store firefox-esr`.

## Control center: `mothctl`

`tools/mothctl` is a Rust 2021, std-only program built as static musl binaries
for amd64 and i386 by `scripts/build-mothctl.sh` (via rust-lld). Both are
staged in `moth-base` (`/usr/lib/moth/mothctl/mothctl-{amd64,i386}`) and
selected by the `/usr/bin/mothctl` wrapper, keeping the package
`Architecture: all` like `fetch`. `MOTH_VERSION` (default `13.0.0`) is baked
into the binary at build time.

- `mothctl` / `mothctl status [--json]`: TUI dashboard (architecture, zram,
  firewall ports, persistence) or plain status on non-terminals.
- `mothctl firewall list|allow|deny|apply`: default-deny base rules plus
  persistent `/etc/moth/firewall.allowed` and temporary
  `/run/moth-firewall.temp` rules (named services ssh, http, https, dns,
  mdns, samba, cups, rsync, vnc, rdp, or raw ports; `--temp 30m` expires via
  `systemd-run`).
- `mothctl ssh on [--temp 30m]|off|status`: allow tcp/22 and start sshd;
  `--temp` opens the firewall only for that long (`>ssh 30m` in the palette).
- `mothctl mem [show|top [N]|drop]`: memory/zram details, top processes and
  clean page-cache drop.
- `mothctl cocoon [init]` (alias of `mothctl persist-setup`): formats an
  unused disk/partition ext4 as `persistence` with `/persistence.conf`
  (`/ union`); on live media only. `/usr/bin/cocoon` is a wrapper.
- `mothctl preset list|info|apply`: applies `/usr/share/moth/presets/*.conf`
  (`rescue`, `writer`, `lan`).
- `mothctl lamp [--dry-run]`: applies the `lan` preset (home LAN node:
  SSH, Samba, CUPS, mDNS, rsync). `/usr/bin/lamp` is a wrapper.
- `mothctl dim on|off|toggle|status`: per-user Dim / Low-Power flag at
  `~/.config/moth/dim` (`MOTH_DIM_FILE` overrides); no root needed.

`moth-base`'s postinst seeds `/etc/moth/firewall.allowed` and depends on
`parted`, `e2fsprogs` and `util-linux` for `cocoon`.

## Firewall

`moth-base` ships `/etc/moth/firewall.nft` and enables
`moth-firewall.service`, whose `ExecStart` is `/usr/bin/mothctl firewall
apply`: it loads the base default-deny ruleset plus every allowed service in
one `nft` transaction. Loopback, replies to outgoing connections, ICMP and
DHCP client replies are allowed; outbound traffic is unrestricted. Rules are
managed with `sudo mothctl firewall allow <service|port> [--temp 30m]` /
`deny`, or `sudo mothctl ssh on`. The service is enabled during the build and
loaded at boot; the postinst never starts it, so an upgrade cannot cut an
active SSH session.

## Deshell additions

The vendored deshell keeps its default Openbox + deshell role and gains the
MOTH look and tools:

- **Memory-pressure indicator** (`deshell/panel/modules/memory.py`,
  `deshell/meminfo.py`): used RAM, zram ratio, breakdown popup, top
  processes and a Free Page Cache button. In Dim mode it polls `/proc` only
  every 6th tick (30 s instead of 5 s).
- **Dim / Low-Power toggle** (`deshell/lowpower.py`,
  `deshell/panel/modules/dim.py`): `dim` pill on the panel (registered by
  `modules_version = 3`), toggles the shared flag, adds the `dim` class to the
  panel (`#panel.dim` CSS), polls the flag every 2 s so `mothctl dim` and
  `>dim` stay in sync.
- **Glow command palette** (`deshell/commands.py`): the launcher (`Super+Space`)
  treats queries starting with `>` as MOTH commands and forwards trailing
  arguments to `argv_for()`; head-token matching means `>ssh 30m` still lists
  `ssh`. Commands: `wifi`, `ssh [30m|off|status]`, `ram`, `status`,
  `firewall`, `persist`, `cocoon [init]`, `lamp [--dry-run]`,
  `dim [on|off|toggle|status]`, `presets`.
- **Offline/weak-network ordering** (`deshell/netmode.py`): offline hides
  online-only entries (MOTH Store, browsers) and puts Links2, w3m and the
  MOTH OS Manual first; weak links move them to the top. Header/status use
  `MOTH // ...`.
- **Theme and config** (`deshell/theme.py`, `deshell/config.py`,
  `deshell/desktop.py`): default palette is the night/charcoal backdrop,
  moon-white `#e6e8ee` foreground and amber `#ffb454` accent; configs older
  than `modules_version = 3` gain the `dim` module after `memory` once.
- **Desktop environment features** (new modules under `deshell/`):
  - `lock.py` + `pam.py`: fullscreen lock screen on every monitor with clock,
    PAM (`login` service) password check in a worker thread, keyboard/pointer
    grab that also blocks WM shortcuts, notification suppression while locked.
  - `screensaver.py`: owns `org.freedesktop.ScreenSaver` on the session bus
    (`Lock`, `GetActive`, `Inhibit`/`UnInhibit`), XScreenSaver-extension idle
    monitor (`libxss1`) for `lock.idle_minutes`, and a logind watcher that
    locks on the session `Lock` signal and before `PrepareForSleep`.
  - `xsettings.py`: minimal XSETTINGS manager (`_XSETTINGS_S0`) publishing
    `Net/ThemeName`, `Gtk/ApplicationPreferDarkTheme`, `Net/IconThemeName` and
    `Gtk/FontName` so every GTK app uses the dark MOTH look.
  - `autostart.py`: XDG autostart (`/etc/xdg/autostart`, `~/.config/autostart`)
    with `Hidden`/`OnlyShowIn`/`NotShowIn`/`TryExec`/delay handling, user
    overrides and Exec field-code expansion; `lxpolkit.desktop` is skipped
    because xinitrc starts it for deshell.
  - `desktop_icons.py` + `trash.py`: desktop icons (Home, Trash, `~/Desktop`
    contents with a `Gio.FileMonitor`), double-click activation, *Open With…*,
    *Rename…*, *Move to Trash* (freedesktop trash spec, no gio binary needed),
    *Properties*, *New Folder*, and the right-click desktop menu.
  - `osd.py`, `actions.py`, `hotkeys.py` (`HotkeyManager`): volume/brightness
    OSD, screenshot to `~/Pictures`, show-desktop toggle via libwnck, and the
    global hotkey set (`Super+L`, `Super+Return`, `Super+E`, `Super+D`,
    `Print`, `XF86Audio*`, `XF86MonBrightness*`), all configurable in
    `[hotkeys]`; the launcher hotkey moved from `Hotkey` to `HotkeyManager`.
  - `notify_center.py` + `panel/modules/notify.py` + `dnd.py`: notification
    history (click = default action, × = dismiss, Clear all), Do Not Disturb
    flag (`~/.config/deshell/dnd`, `deshell --dnd`, `>dnd`) and the panel bell
    with unread count / amber `DND` pill.
  - `systemmon.py` + `panel/modules/system.py`: `/proc` and `/sys` probes
    (CPU, load, network, temperature, uptime) and the panel `system` module
    with a detail popup.
  - `screenshot.py`: full screen, region selection overlay (`Shift+Print`) and
    delayed capture (`Ctrl+Print`), saved to Pictures and copied to the
    clipboard; `deshell --screenshot [--region] [--delay N]` for scripts.
  - `windowops.py`: EWMH tiling (`_NET_MOVERESIZE_WINDOW`) for
    `Super+Left/Right/Up/Down`, moving windows between desktops
    (`Super+Shift+Left/Right`) and the workspace overview (`Super+W`).
  - `clipboard.py`: clipboard history (owner-change tracking) and the
    `Super+V` picker.
  - `screensaver.py` (`DpmsManager`): turns the display off after
    `[power] dpms_minutes` idle; `launcher.py`: recently used apps first,
    category chips and the per-tile right-click menu (Launch / Hide);
    `commands.py`: `>lock`, `>dnd`, `>shot` palette commands.
  - `config.py`/`theme.py`: `[lock]`, `[hotkeys]`, `[session]`, `[power]`,
    `[screenshot]` sections, `[desktop]` icon / `[theme]` XSETTINGS options,
    notification history size and panel `modules_version = 4` (adds `system`
    and `notify` once for older configs), plus CSS for the lock screen, OSD,
    desktop icons/menus, notification centre, system popup, clipboard picker,
    workspace overview and launcher category chips.
  - `moth-settings`: new **Desktop** page (`pages.py` `DesktopPage`) for the
    theme/XSETTINGS values, desktop icons, lock/DPMS times, autostart,
    screenshot options and all hotkeys; `system.update_deshell_config` keeps
    the new sections; Appearance no longer downgrades `modules_version`.
  - `__main__.py`: `deshell --lock` asks the running shell to lock through
    `org.freedesktop.ScreenSaver.Lock`.
  - Openbox: `/etc/xdg/moth/openbox/rc.xml` (MOTH theme, root right-click and
    scrot/Konqueror bindings removed, keybindings deshell owns removed),
    `/etc/xdg/moth/openbox/menu.xml` fallback, `/usr/share/themes/MOTH`
    Openbox theme; `xinitrc` starts `openbox --config-file` with it.
  - Packaging: new files are part of `moth-desktop` (`etc/xdg/moth/openbox`
    as conffiles, `usr/share/themes/MOTH`, `libxss1` dependency and package
    list entry).
- Login shells and the MOTD use the matching `MOTH OS // 13` style
  (`/etc/profile.d/moth-prompt.sh`, `/usr/lib/moth/write-live-motd`).

## What the build changes

- Renames the kernel/initrd to `/live/vmlinuz` and `/live/initrd.img`, rewrites
  the isolinux labels ("MOTH OS 13"), and adds `persistence` to the default
  command line (`hostname=moth`).
- On amd64, embeds a FAT ESP (shim + signed GRUB + GRUB menu) as a second
  El Torito boot image and repacks the ISO with xorriso as a BIOS + UEFI
  hybrid (`-isohybrid-mbr` + `-isohybrid-gpt-basdat`); i386 stays
  isolinux-only.
- Creates an isolated empty cpio `bootlogo` archive (live-build 3.0 workaround).
- Copies hooks from `config/hooks/live/*.chroot` into `config/hooks/*.chroot`,
  since the host live-build version only honours the latter. The TV-only
  `0750-tv-packages.chroot` is copied only for `amd64-tv`; normal builds strip
  the TV files/menu entry and do not stage `moth-tv_*.deb`.
- Writes `/usr/lib/os-release` (MOTH OS 13, `ID=moth`), `/etc/issue`, hostname
  `moth`, enables `NetworkManager`, `moth-rfkill`, `zramswap`, `earlyoom`, `moth-resolv`, volatile
  journald, the default-deny `moth-firewall`, and the live user with
  passwordless sudo and tty1 autologin.
- Installs deshell system-wide (`/usr/lib/deshell` + `/usr/bin/deshell`) because
  the upstream installer is per-user, and ships a default
  `/etc/X11/xinit/xinitrc` that starts the installed desktop chosen at install
  time (Openbox + deshell by default, or KDE Plasma, GNOME, Cinnamon, MATE,
  Budgie, UKUI, Xfce, LXQt, LXDE, Enlightenment, Sugar, Window Maker + GNUstep,
  Yami on amd64 via sway/Wayland, or MOTH OS TV (Kodi) on amd64). On the
  normal live medium the session is opt-in: `startx` on a text console (`sway`
  for Yami). The TV live medium auto-starts the Kodi TV session on tty1; on an
  installed TV system tty1 autologin does the same.
- Installs the `moth-*` update packages, so the desktop, browser and base
  files are dpkg-owned and upgrade through apt.

Disk images remove autologin, require a password for `sudo`, rewrite the MOTD
for an installed system, label the disk `moth`, use `GRUB_DISTRIBUTOR="MOTH OS"`,
and regenerate SSH host keys.

## License

MIT
