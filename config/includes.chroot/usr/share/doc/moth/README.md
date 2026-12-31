# MOTH OS 13 (bookworm)

MOTH OS (飞蛾系统) is the continuation of the MOTH OS 12.x series: Debian 12 based,
command-line first, for old PCs. This medium also carries an optional
graphical desktop: Xorg + Openbox + the deshell shell by default; KDE Plasma,
GNOME, Cinnamon, MATE, Budgie, UKUI, Xfce, LXQt, LXDE, Enlightenment, Sugar and
Window Maker + GNUstep can be chosen at install time. On amd64, the Yami
Wayland shell (on sway) is also offered; these choices need Internet access
and more disk space. The dedicated amd64 **MOTH OS TV** ISO
(`moth-13-amd64-tv.iso`) is the media-center edition: Kodi 20 auto-starts on
the TV with MOTH branding and exits to Openbox + deshell with a terminal.

Version 13 keeps the 12.x base and the deshell desktop, and adds the
unified MOTH "moth" look: a low-glare night palette with moon-white text and a
fluorescent amber lamp accent, the MOTH // naming system, a **Dim / Low-Power
mode** panel toggle, the **glow command palette** (`>ssh 30m`, `>dim`, ...),
and the `mothctl` control center (`cocoon`, `lamp`, `dim`). Packages from the
12.x series upgrade in place through the same signed APT repository.

## Live session

- user `user`, password `live`, autologin on tty1, passwordless `sudo`
- consoles: tty1 and tty2–6 (Ctrl+Alt+F2 … F6)
- desktop: run `startx` on tty1 (X + Openbox + deshell; 512 MB RAM recommended)
- MOTH OS TV ISO (amd64): tty1 logs in and starts Kodi automatically; exit
  Kodi to reach Openbox + deshell and a terminal (1 GB RAM recommended)

## Desktop

On an installed system with automatic login (the default), tty1 logs in as
`user` and starts the chosen desktop automatically; Ctrl+Alt+F2 gives a
console. The live medium stays on the text console: log in and run

```sh
startx
```

The default desktop is Openbox + deshell. On amd64 the installers also offer
**MOTH OS TV (Kodi)** (`DESKTOP=tv`), which is included and preselected on the
dedicated TV ISO and downloaded from the MOTH OS repository plus Debian on a
normal amd64 ISO. The installers can also install
KDE Plasma, GNOME, Cinnamon, MATE, Budgie, UKUI, Xfce, LXQt, LXDE,
Enlightenment, Sugar or Window Maker + GNUstep from Debian; those choices need
Internet access during installation. Other desktop environments from the wider
Linux landscape are not packaged in Debian 12 (bookworm), so they cannot be
chosen. On amd64, **Yami**
(https://github.com/Trendorin/yami) is available as a Wayland shell on sway:
it installs the sway/Wayland packages from Debian and downloads Yami's signed
prebuilt release from GitHub during installation. Yami is not available on
i386, needs Internet access in the live session, and is a heavier install
(roughly 0.7 GB of packages and dependencies in total, plus Yami binaries
and the `cliphist` clipboard helper downloaded from GitHub).

The choice is saved in `/etc/moth/desktop` (for example `DESKTOP=xfce` or
`DESKTOP=yami`); edit that file to switch between already-installed desktops,
then restart the session. For Yami, log in on tty1 and run `sway` (not
`startx`); its launcher (`Mod+Space`), settings (`Mod+S`), lock (`Mod+Escape`),
power menu (`Mod+Shift+E`) and terminal (`Mod+T` for kitty) are bound in
`~/.config/sway/config` (`Mod` is the Super/Windows key), and `~/.local/bin`
holds `yami`, `yami-shell`, `yami-agents` and `cliphist`. If `startx` is run
while `DESKTOP=yami`, it prints a hint and exits.

Yami installs get a patched Debian `sway` package (`1.7-6+moth1`): stock
bookworm sway 1.7 stacks the oldest layer-shell surface on top, which draws
Yami's dim layer over its wizard and settings dialogs and swallows their mouse
clicks. Yami's optional "login screen" module (`yami-greet`) draws inside niri,
which bookworm does not ship; MOTH OS masks `greetd.service` so toggling that
module cannot replace the tty1 autologin with a text greeter. Keep MOTH OS's
tty1 login/autologin. The Yami wizard is also keyboard-navigable: Tab and
Shift+Tab move between steps, Enter advances or confirms, and Esc asks before
leaving.

`Super+Space` opens the deshell launcher, and right-clicking the desktop opens
deshell's own desktop menu (Terminal, Files, Applications, New Folder,
wallpaper/display settings, Lock Screen and the power actions). Programs found
in the launcher include Terminal, PCManFM and, on the live medium, "Install
MOTH OS to disk". Log out from the panel power menu or the desktop menu, or
switch back to a text console with Ctrl+Alt+F2.

### MOTH OS TV (Kodi, amd64 only)

The media-center session runs Kodi 20 (`kodi`, bookworm 20.1) inside the normal
X11 session: `xinitrc` starts Openbox with the MOTH config and deshell
underneath, then `moth-tv-kodi` runs `kodi --fullscreen` on top. Exiting Kodi
leaves the Openbox + deshell desktop and terminal available; relaunch Kodi from
the launcher, the Openbox menu entry **MOTH TV (Kodi)**, or
`moth-tv-kodi` in a terminal. From a text console `moth-tv-kodi` (or `startx`
with `DESKTOP=tv`) starts the TV session. Logging out of deshell returns to the
tty1 console; Ctrl+Alt+F2 gives a console while the TV session runs.

The `moth-tv` metapackage (amd64) depends on `moth-base`, `moth-desktop` and
the Kodi stack: `kodi`, `kodi-pvr-iptvsimple`, `kodi-inputstream-adaptive`,
`kodi-inputstream-rtmp`, `kodi-inputstream-ffmpegdirect`,
`kodi-peripheral-joystick`, `kodi-visualization-spectrum`, `libcec6`,
`cec-utils`, `ir-keytable`, `lirc`, `lirc-x`, `evtest` and `joystick`. It does
not pull in a browser, so the TV stays lean; the dedicated TV ISO is
browser-free (links2/w3m stay available; `sudo apt install moth-browser` adds
Helium), while Helium remains on the normal amd64 ISO. On the TV ISO all of
this is preinstalled in the squashfs and the live user's Kodi data is seeded
with the MOTH splash at
`~/.kodi/media/splash.jpg`; `moth-tv-kodi` also seeds it on first run for other
users. Kodi stores its settings under `~/.kodi` (or `$KODI_DATA`), which
persists with the rest of the system on an installed disk and on live
persistence.

Remote and media notes:

- **HDMI-CEC**: Kodi's built-in CEC adapter support uses `libcec6`; test the
  adapter from a terminal with `cec-client -l` and `cec-client -m` (or use
  Kodi's Settings -> System -> Input -> Peripherals -> CEC Adapter).
- **Infrared remotes**: kernel rc-core remotes are handled by `ir-keytable`
  (default keymaps in `/etc/rc_maps.cfg`; test events with `ir-keytable -t`
  or `evtest`). `lirc`/`lirc-x` (`lircd`, `irxevent`, `irw`) are installed for
  serial/LIRC remotes and traditional key mapping. A remote that presents as a
  keyboard/consumer-control device works with Kodi directly.
- **Controllers**: `kodi-peripheral-joystick` plus `joystick`/`evtest` support
  gamepads and joysticks.
- **TV and streaming**: `kodi-pvr-iptvsimple` provides IPTV Simple Client for
  M3U/EPG playlists; the Adaptive, RTMP and FFmpegDirect inputstream addons are
  included for HLS/MPEG-DASH and RTMP streams. Android TV/DRM streaming apps
  are not part of the edition.
- **Kodi data**: enable IPTV Simple Client, skins and add-ons in Kodi's
  Settings/Add-ons as usual; configuration lives in `~/.kodi`.

The panel uses the MOTH palette: charcoal night backdrop, moon-white text and
an amber lamp accent. It includes a **memory-pressure indicator** showing used
RAM and the zram compression ratio (amber below 20% available memory, red
below 10%; earlyoom acts at 5%). Click it for the breakdown, the top memory
processes and a **Free Page Cache** button. Next to it, the **dim** pill is the
Dim / Low-Power toggle.

### Desktop environment (deshell)

deshell is a complete desktop environment on top of Openbox (which provides
the window manager: window frames, Alt+Tab, workspaces):

- **Desktop icons** — Home, Trash and the files and folders in `~/Desktop`
  are shown on the wallpaper. Double-click a folder to open it in PCManFM, a
  file with its default application (or choose *Open With…*), Trash in
  PCManFM's trash view. Right-click an icon for *Open*, *Open With…*,
  *Rename…*, *Move to Trash* and *Properties*; right-click empty desktop
  space for the desktop menu. The folder is watched, so new files appear at
  once. Turn icons off with `icons = false` in `[desktop]`.
- **Lock screen** — `Super+L`, the power menu's *Lock*, `deshell --lock`,
  `loginctl lock-session` and the lock key on a laptop all cover every monitor
  with the MOTH lock screen. The password is checked through PAM (the `login`
  service) in the background; notifications are suppressed while locked.
  After `idle_minutes` (default 10, `0` disables) without input the session
  locks by itself, and it locks before the machine suspends. Applications can
  hold an idle-lock inhibitor through the standard
  `org.freedesktop.ScreenSaver` D-Bus service (for example while playing a
  video).
- **Global hotkeys** — `Super+Space` launcher, `Super+L` lock, `Super+Return`
  terminal, `Super+E` files, `Super+D` show desktop, `Print` screenshot
  (saved to `~/Pictures`, copied to the clipboard, with an on-screen
  confirmation), `Shift+Print` region screenshot (drag a rectangle, Esc
  cancels), `Ctrl+Print` delayed screenshot (`[screenshot] delay_seconds`,
  default 3 s), the volume keys (`XF86AudioRaiseVolume`,
  `XF86AudioLowerVolume`, `XF86AudioMute`) with a volume OSD, and the
  brightness keys (`XF86MonBrightnessUp/Down`) with a brightness OSD.
  Window management: `Super+Left`/`Super+Right` tile the active window to
  half of the screen, `Super+Up` maximizes/restores, `Super+Down`
  minimizes (or unmaximizes), `Super+Shift+Left`/`Right` move the window to
  the previous/next desktop and follow it, `Super+W` opens the **workspace
  overview** (all desktops and their windows; click to switch, 1–9 jumps,
  Esc closes). `Super+V` opens the **clipboard history** (texts copied while
  the session runs; Enter copies the selected entry back). Every binding can
  be changed or disabled in `[hotkeys]` (the launcher shortcut lives in
  `[launcher] hotkey`) in `~/.config/deshell/config.toml`, or in
  **Settings → Desktop**.
- **Notification centre and Do Not Disturb** — the bell button on the panel
  shows the number of notifications in the history. Clicking it opens the
  centre: click an entry to invoke its default action, × to dismiss, Clear to
  remove all, DND toggles Do Not Disturb. With DND on (amber `DND` pill; also
  `deshell --dnd on|off|toggle|status` or `>dnd` in the launcher) no toasts
  pop up, but notifications still land in the centre. Notifications are also
  suppressed while the screen is locked.
- **System monitor** — the panel's `CPU 12% 45°C` indicator shows processor
  usage and the highest readable temperature (thermal zones and hwmon);
  clicking it opens CPU, load average, temperature, network rates and uptime.
- **Power saving** — after `[power] dpms_minutes` (default 5) without input
  the display is turned off with DPMS (`xset dpms force off`); the idle lock
  follows at `[lock] idle_minutes`.
- **Launcher extras** — the launcher shows recently used applications first
  when the search box is empty, has category chips (All, Internet, Office,
  Graphics, Sound & Video, Games, Development, System, Utilities, Settings,
  ...) and a right-click menu on each tile (*Launch*, *Hide from Launcher*;
  hidden entries are kept in `~/.config/deshell/hidden_apps.json`).
- **Autostart** — XDG autostart applications from `/etc/xdg/autostart` and
  `~/.config/autostart` are started with the session (`Hidden`, `OnlyShowIn`,
  `NotShowIn`, `TryExec`, delays and user overrides are honoured). Turn it off
  with `autostart = false` in `[session]`.
- **Theme for all GTK apps** — deshell is the session's XSETTINGS manager and
  publishes the dark variant of the GTK theme (`Adwaita:dark`), icon theme and
  font to every GTK application, so PCManFM, Settings and the Store match the
  desktop. Change them in **Settings → Desktop**.
- **Openbox theme** — the window decorations use the MOTH Openbox theme
  (charcoal titlebars, amber buttons, dark menus) from
  `/etc/xdg/moth/openbox/rc.xml` and `/usr/share/themes/MOTH`; the desktop
  right-click is handled by deshell, not by an Openbox root menu.
- **Settings** — **Settings → Desktop** edits the theme/XSETTINGS values,
  desktop icons and size, lock screen and DPMS times, autostart, screenshot
  options and every global hotkey; changes are written to
  `~/.config/deshell/config.toml` and apply after logging out and back in.

The power menu and desktop menu use the same MOTH palette and confirmation
dialogs; the desktop menu's *Change Wallpaper…* and *Display Settings…* open
the matching page in MOTH OS Settings.

### Dim / Low-Power mode

Dim mode switches the desktop to a darker low-glare palette, dims the panel
indicators and slows background refreshes (the memory indicator reads `/proc`
only every 30 seconds instead of every 5). Toggle it with:

- the **dim** pill on the panel (`DIM` in an amber pill when active),
- the launcher palette: `>dim` (toggle), `>dim on`, `>dim off`,
- the terminal: `mothctl dim on|off|toggle|status` (no root needed).

The state is per user and shared by all three through `~/.config/moth/dim`
(`$XDG_CONFIG_HOME/moth/dim`; override with `MOTH_DIM_FILE`). It takes
effect immediately and does not need a restart.

### Glow command palette

The launcher search doubles as a command palette: type `>` to list the MOTH
control commands. Arguments after the command word are honoured:

| Palette entry | What it does |
|---|---|
| `>wifi` | Open Settings on the Network page (scan/connect Wi-Fi) |
| `>ssh` / `>ssh on` | Allow tcp/22 (persistent) and start sshd |
| `>ssh 30m` | Allow tcp/22 for 30 minutes only (`s`/`m`/`h`/`d`, e.g. `1h30m`) |
| `>ssh off` | Disable sshd and close tcp/22 |
| `>ssh status` | Show SSH and firewall state in a terminal |
| `>ram` | Memory details, top processes, free page cache |
| `>status` | Open the `mothctl` control center |
| `>firewall` | Show the default-deny firewall rules |
| `>persist` | Live persistence setup (`mothctl persist-setup`) |
| `>cocoon` / `>cocoon init` | Grow live persistence (`mothctl cocoon`) |
| `>lamp` | Apply the home-LAN preset (SSH, Samba, CUPS, mDNS, rsync) |
| `>lamp --dry-run` | Show the LAN preset plan without changing anything |
| `>dim` / `>dim on|off|toggle` | Toggle or set Dim / Low-Power mode |
| `>presets` | List hardware-revival presets |

Without a default route the launcher shows **OFFLINE**, hides online-only
entries such as the app store and browsers, and puts the MOTH OS Manual,
Links2 and w3m first (their launcher entries start on the local copy of this
manual). On a weak Wi-Fi link they move to the top instead of being hidden.
The console prompt and MOTD use the matching `MOTH OS // 13` style.

The default file manager is **PCManFM**: open it from the launcher or run
`pcmanfm`. It is a small GTK file manager that stays usable on 256–512 MB.
The desktop installs the helpers PCManFM needs, so the usual file-manager
features work without extra packages:

- **Trash**: "Move to Trash" and the Trash view (GVFS).
- **Removable media**: USB sticks and external disks appear under Places,
  mount when opened and can be ejected (GVFS + udisks2).
- **Archives**: right-click an archive for "Extract Here"/"Extract To", or
  select files and use "Compress"; xarchiver handles zip, tar, 7z and more.
- **Network shares**: "Go > Network" and "Go > Connect to Server" browse
  Windows/SMB, SFTP/SSH and NFS shares (gvfs-backends).
- **Open Terminal Here**: in the Tools menu, using xterm.
- **Authorisation**: lxpolkit starts with the session, so mounting an
  internal disk or another privileged action can ask for a password.
- **Places**: Documents, Downloads, Music, Pictures and Videos are created
  on first login (xdg-user-dirs) and added to PCManFM's Places list once.

The default browser is **Helium** on amd64 and **Firefox ESR** on i386. Helium
has no 32-bit build, so the i386 edition ships Debian's Firefox instead.
`xdg-open`, `x-www-browser` and `$BROWSER` all point at the right browser.
Links2 and w3m remain available for low-RAM or text-only use.

## Languages

MOTH OS installs every Debian locale (`locales-all`) and Noto fonts for Latin,
Greek, Cyrillic, Arabic, Hebrew, Armenian, Georgian, Indic, Southeast Asian and
other scripts, plus Noto CJK and colour emoji. IBus engines for Chinese,
Japanese, Korean, Indic and many other input methods start with the desktop.

Pick a language and keyboard layout:

```sh
sudo moth-language                 # menu of common languages
sudo moth-language de_DE.UTF-8 de  # or set both directly
moth-language --list               # every locale and XKB layout
moth-language --current
```

The installer asks for the language and keyboard before the user password,
switches the live session to the chosen layout first, and writes the same
settings to the installed system, so the password is typed with the layout
the installed system uses. Layouts without Latin letters (`ru`, `ar`, `jp`,
`kr`, and others) are paired with `us` as the first layout (`us,ru`) and
Alt+Shift switches between them, so a Latin password can always be typed. The
console, the X11 desktop and Yami (sway) all use `/etc/default/keyboard`. Log
out and log in again (or reboot) after changing the locale or console keymap;
the keyboard layout applies immediately inside a running X11 or Yami/sway
session. PCManFM, Openbox and the other GTK applications use the translation
shipped with their packages. Use `ibus-setup` to choose input engines;
Helium's own interface remains English.

## Settings

Start **Settings** from the launcher, or run `moth-settings` in a graphical
session. It has pages for:

- **Language** — every installed locale and XKB layout; same files as
  `moth-language`.
- **Appearance** — wallpaper, accent colour, panel position, height and font
  size. Saved to `~/.config/deshell/config.toml`; log out and back in to apply.
  Older configs are migrated automatically to the MOTH palette and gain the
  `dim` panel module (`modules_version = 3`).
- **Display** — resolution and rotation for a connected screen, saved to
  `~/.config/moth/display.conf` and reapplied by the X session.
- **Network** — interface status, Wi-Fi scan and WPA/WPA2 or open connection.
  Passwords are passed to `wifi-connect` on stdin, not on the command line.
- **Date & Time** — time zone and automatic network time.
- **About** — MOTH OS, Debian, kernel, CPU, memory, disk and project links.

System changes ask for authentication through PolicyKit (the lxpolkit agent).
A single page can be opened directly, for example `moth-settings display`.

## Network

MOTH OS uses **NetworkManager** for wired and wireless networking, so Ethernet
works as soon as a cable is plugged in and Wi-Fi reconnects automatically after
the first successful connection. `wifi-connect` is a small wrapper around
`nmcli` and is what Settings uses.

```sh
nmtui                            # text UI: activate Wi-Fi, pick an SSID, enter password
nmcli device wifi list           # nearby networks
sudo wifi-connect "SSID" "password"
nmcli device status              # connection state and IP addresses
ip -br a
cat /etc/resolv.conf
```

If no wireless interface appears, check whether the driver and firmware
loaded:

```sh
lspci -nnk | grep -A3 -i net     # card model and "Kernel driver in use"
dmesg | grep -iE 'firmware|iwlwifi|rtw|mt79|ath'
rfkill list                      # soft/hard blocks (moth-rfkill clears soft blocks)
```

If `dmesg` reports a missing firmware file, the card needs a newer
`firmware-*` package or kernel than bookworm ships (common for very recent
Wi-Fi 6E/7 laptops). A USB Ethernet adapter or phone USB tethering works
immediately; on a live session, `sudo apt update` can install backports once
any connection is available.

```sh
sudo mothctl ssh on              # allow tcp/22 and start sshd; or: >ssh in the launcher
sudo mothctl ssh on --temp 30m   # temporary window, expires by itself
```

SSH is installed but off by default.

## Sound

MOTH OS ships PulseAudio (`pactl`), ALSA utilities (`alsamixer`, `amixer`,
`aplay`), ALSA UCM profiles, `pavucontrol` and the Intel SOF/SST firmware
packages. The deshell panel has a volume indicator; the volume media keys
adjust or mute it with an on-screen display. `moth-audio-init.service`
unmutes Master/PCM/Speaker/Headphone at 70% on first boot (later boots restore
the saved ALSA mixer state).

```sh
pavucontrol                      # GUI: output device, volume, per-app volume
alsamixer                        # console mixer (F6 selects the sound card)
amixer sset Master 70% unmute
aplay -l                         # list playback devices
lspci -nnk | grep -A3 -i audio   # HDA/SOF controller and driver
dmesg | grep -iE 'snd|sof|firmware'
```

If `aplay -l` shows no card, the kernel driver or firmware for that codec is
missing (common on very new laptops with SOF / CS35L41). Check `dmesg` for the
missing `firmware-*.bin`; `firmware-sof-signed` and `firmware-intel-sound` are
already installed. If the card exists but is silent, open `pavucontrol` and
make sure the default output is Speakers/Headphones rather than HDMI, and
check the Output Devices tab is not muted.

## Control center: `mothctl`

`mothctl` is a small static binary (amd64 and i386, no runtime dependencies)
that gives the console a single control center:

```sh
mothctl                         # interactive dashboard (TUI on a terminal)
mothctl status [--json]         # architecture, memory/zram, firewall, persistence
mothctl mem [show|top [N]|drop] # memory details, top processes, drop page cache
mothctl firewall list|allow|deny|apply
mothctl ssh on [--temp 30m]|off|status
mothctl cocoon [init]           # grow live persistence (same as persist-setup)
mothctl lamp [--dry-run]        # apply the 'lan' home-LAN preset
mothctl dim on|off|toggle|status
mothctl preset list|info|apply
mothctl version
```

`cocoon` and `lamp` are also installed as wrappers (`/usr/bin/cocoon`,
`/usr/bin/lamp`) for `mothctl cocoon` and `mothctl lamp`.

The dashboard shows the architecture (i386/amd64, SSE2), zram compression,
allowed firewall ports and the persistence mode. Up/Down or `j`/`k` select a
service, Enter toggles its persistent firewall allow, `d` drops page cache, `s`
toggles SSH, `r` refreshes and `p` starts persistence setup. Read-only views
work as any user; changes need root (`sudo` or `pkexec mothctl`). Without a
terminal `mothctl` prints the plain status text.

## Firewall

Inbound connections are denied by default by `moth-firewall.service`
(nftables). Loopback, replies to outgoing connections, ping and DHCP are
allowed. SSH is installed but off, and stays closed until you allow it:

```sh
sudo mothctl ssh on                    # allow tcp/22 and start sshd
# or in two steps:
sudo mothctl firewall allow ssh        # persistent allow for tcp/22
sudo systemctl start ssh
```

`sudo mothctl firewall allow <service|port> [--temp 30m]` also accepts the
named services `http`, `https`, `dns`, `mdns`, `samba`, `cups`, `rsync`, `vnc`
and `rdp`, or raw ports such as `22`, `tcp/8080` or `udp/5353`. Persistent
rules live in `/etc/moth/firewall.allowed` and temporary rules in
`/run/moth-firewall.temp` (they expire on their own). `mothctl firewall list`
shows both, `sudo mothctl firewall deny <target>` removes them, and
`sudo systemctl reload moth-firewall` re-applies the ruleset. The base file
`/etc/moth/firewall.nft` stays the default-deny ruleset and normally needs
no edits.

## Presets and scenarios

Hardware-revival presets are small files in `/usr/share/moth/presets/`.
`mothctl preset list` shows them, `mothctl preset info <name>` explains the
packages, services and firewall rules, and `sudo mothctl preset apply <name>`
applies one (`--dry-run` only prints the plan). `sudo mothctl lamp` (or the
`lamp` wrapper / `>lamp`) is the friendly shortcut for the `lan` preset.

| Preset | For | Includes |
|---|---|---|
| `rescue` | failing disks and rescue work | smartmontools, testdisk, gddrescue, memtester, stress-ng, sleuthkit, cryptsetup, ntfs-3g, dosfstools, e2fsprogs, xfsprogs, btrfs-progs, exfatprogs, rsync |
| `writer` | minimal terminal, writing and retro development | wordgrinder, neovim, vim, tmux, mc, calcurse, newsboat, tig, git, gcc, make, gdb, python3, minicom, picocom, frotz |
| `lan` | home LAN node | Samba, CUPS, Avahi, rsync; enables `smbd`, `nmbd`, `avahi-daemon` and `cups`; allows `ssh`, `samba`, `cups` and `mdns` through the firewall |

Two metapackages describe the two everyday roles of a MOTH machine:
`moth-lamp` (the low-power CLI scenario: `moth-base` plus `lamp`/`dim`) and
`moth-desk` (`moth-base` + `moth-desktop` + `moth-browser`, the full desktop).
A third, `moth-tv` (amd64 only), adds the Kodi media center and the CEC/IR/
controller stack on top of `moth-base` + `moth-desktop`.

## Persistence: `cocoon`

Create an ext4 partition labelled `persistence` with `/ union` in
`persistence.conf`; the command line already contains `persistence`, so
changes under `/` survive reboots. On the live medium `mothctl cocoon` (or the
`cocoon` wrapper / `>cocoon`) prepares a USB stick or spare partition for you:

```sh
sudo mothctl cocoon                # or: sudo mothctl persist-setup
mothctl status                     # shows Persistence: active after a reboot
```

It erases the chosen device, writes `/persistence.conf`, and asks you to
reboot. `--device /dev/sdX` selects a device directly and `--dry-run` only
prints the plan. `cocoon init` is accepted as the same step. The installed
marker lives at `/etc/moth/installed`.

## Updates

MOTH OS components come from the MOTH OS apt repository, signed by the archive
key from the 12.x series, already configured:

```sh
sudo apt update && sudo apt upgrade
```

`apt` installs new packages needed by an upgrade; `apt-get upgrade` does not,
so use `sudo apt upgrade` (not `apt-get upgrade`) if a release adds a package
such as PCManFM. If a newly installed application does not appear in the
launcher, restart the desktop session: deshell scans applications at startup.

The repository packages are:

For new installs: `moth-base`, `moth-desktop`, `moth-browser`, `moth-keyring`,
`moth-repo`, `moth-lamp`, `moth-desk`, and `moth-tv` (amd64 media-center
edition). `moth-repo` depends on `moth-keyring`.

The repository `Release` is signed by the archive key; the identity and
fingerprint are deliberately unchanged from the 12.x series:

```
Fingerprint: DC18 1961 AEEF C176 D809  917A 54A9 58D0 051A 5060
```

The keyring is at `/usr/share/keyrings/moth-archive-keyring.gpg` and
`/etc/apt/sources.list.d/moth.list` uses
`deb [signed-by=/usr/share/keyrings/moth-archive-keyring.gpg] https://moth.nl0.net/repo ./`.
Check the installed key with
`gpg --show-keys --with-fingerprint /usr/share/keyrings/moth-archive-keyring.gpg`;
a copy is also published in the repository directory. On older systems run
`sudo moth-enable-repo` once to write the signed-by sources line (and
`--install` to also install/upgrade the packages).

### Upgrading from the 12.x series

A normal `sudo apt update && sudo apt upgrade` migrates the system. Existing
12.x apt sources use the legacy `https://qqqqr250.github.io/olddeb/repo` URL;
it keeps serving the same signed repository as a mirror, so the transitional
packages are found:

- Empty transitional packages keep the 12.x package names installable at
  13.0.0 and depend on `moth-base`, `moth-desktop`, `moth-browser`, `moth-repo`
  and `moth-base`.
- The new packages use `Breaks`/`Replaces` on the legacy package names below
  13.0.0, so dpkg replaces the old files cleanly; the transitional packages
  can be removed once the upgrade is done.
- `moth-base`'s postinst migrates the state in the 12.x state directory to
  `/etc/moth` (`firewall.allowed`, `desktop`, `installed` and a legacy
  `firewall.nft`). Existing `/etc/moth` files always win.
- `moth-repo`'s postinst removes the old apt source list and archive keyring
  from `/etc/apt/sources.list.d` and `/usr/share/keyrings`, and switches to
  `/etc/apt/sources.list.d/moth.list` signed by `moth-keyring`.
- Desktop and launcher entries, icons, services (`moth-firewall.service`,
  `moth-resolv.service`), profile/sysctl/journald files and Python modules are
  renamed from the 12.x names to `moth-*`/`moth_*`.

Upgrading a live session runs in RAM: the language packages install about
750 MB, so give the live session about 2.5 GB. On an installed system the
packages go to disk, so 512 MB is still enough; install first if the live
upgrade runs out of space.

## Install to disk

On the live desktop, open **Install MOTH OS to disk** from the launcher (or
run `moth-installer`). The graphical wizard asks for the target disk, computer
name, user password, language and keyboard layout, then shows a summary before
anything is written. It installs GRUB and shows the progress of each stage.
On UEFI systems (amd64) it creates a GPT disk with an EFI System Partition and
installs the Microsoft-signed shim + Debian-signed GRUB, so the system boots
with Secure Boot enabled; on BIOS it installs GRUB to the MBR as before.
The same options — desktop environment, automatic desktop login, SSH and LUKS
encryption — are available in the wizard.

The desktop environment defaults to the included Openbox + deshell. On the
dedicated amd64 TV ISO, MOTH OS TV (Kodi) is included as well and preselected;
choosing it installs offline from the medium. On a normal amd64 ISO, MOTH OS TV
downloads `moth-tv` from the MOTH OS repository and Kodi from Debian, so it
needs Internet access. Choosing KDE Plasma, GNOME, Cinnamon, MATE, Budgie,
UKUI, Xfce, LXQt, LXDE, Enlightenment, Sugar or Window Maker + GNUstep
downloads it from Debian during installation, so it needs Internet access in
the live session. No display manager is installed; the chosen session still
starts through the tty1 autologin and `startx`. On amd64, Yami (Wayland on
sway) is also offered; it needs Internet access and more disk space, its shell
is downloaded from GitHub during installation, and it starts with `sway`
instead of `startx`. The TV choice is hidden and rejected on i386, which does
not carry Kodi.

On the console, run:

```sh
sudo install-to-disk
```

The text installer asks the same questions in a terminal. Everything on the
target disk is erased. By default the installed system autologins `user` on
tty1 and starts the desktop; choose manual login to keep the text console.
`sudo` always asks for the password. The default hostname is `moth`.

To encrypt the system, enable encryption in the wizard (or answer yes to the
LUKS question in the text installer). The installer creates a small
unencrypted `/boot` partition and puts the rest of the system in a LUKS2
container; GRUB loads the kernel from `/boot` and the initramfs asks for your
encryption passphrase at every boot. The passphrase is separate from the user
password. Encryption needs `cryptsetup` and `cryptsetup-initramfs`; the
installer offers to fetch them if the live medium does not already include
them, so this step needs network access on older media.

## Fetch

`fetch` shows an animated 3D MOTH logo with live system information. It is
included in `moth-base`, so a normal upgrade delivers it:

```sh
sudo apt update && sudo apt upgrade
fetch
```

A small transitional package keeps the legacy 12.x fetch package name
installable during upgrades; it just installs `moth-base`. The
logo is `/etc/fetch/logo.txt`; put your own ASCII art in
`~/.config/fetch/logo.txt` to override it. `fetch --help` lists the options
(`--frames`, `--duration`, `--size`, `--no-info`, ...).

## Low-RAM machines

zram (50 %, zstd), earlyoom and volatile journald are enabled. Check with
`sudo zramctl ; free -h`, the **memory indicator** on the deshell panel, or
`mothctl mem` (`sudo mothctl mem drop` frees clean page cache when memory is
tight). Dim / Low-Power mode (`mothctl dim toggle`) further reduces the
desktop's own background activity.

## More

- https://moth.nl0.net/
- https://github.com/qqqqr250/moth-os
