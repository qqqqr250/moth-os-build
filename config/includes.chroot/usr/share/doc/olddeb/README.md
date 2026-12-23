# OldDeb 12 (bookworm)

Debian 12 based, command-line first, for old PCs. This medium also carries an
optional graphical desktop: Xorg + Openbox + the deshell shell by default;
Xfce, LXDE, LXQt, MATE, Cinnamon, KDE Plasma and GNOME can be chosen at
install time. On amd64, the Yami Wayland shell (on sway) is also offered; it
needs Internet access and more disk space.

## Live session

- user `user`, password `live`, autologin on tty1, passwordless `sudo`
- consoles: tty1 and tty2–6 (Ctrl+Alt+F2 … F6)
- desktop: run `startx` on tty1 (X + Openbox + deshell; 512 MB RAM recommended)

## Desktop

On an installed system with automatic login (the default), tty1 logs in as
`user` and starts the chosen desktop automatically; Ctrl+Alt+F2 gives a
console. The live medium stays on the text console: log in and run

```sh
startx
```

The default desktop is Openbox + deshell. The installers can also install
Xfce, LXDE, LXQt, MATE, Cinnamon, KDE Plasma or GNOME from Debian instead;
those choices need Internet access during installation. On amd64, **Yami**
(https://github.com/Trendorin/yami) is available as a Wayland shell on sway:
it installs the sway/Wayland packages from Debian and downloads Yami's signed
prebuilt release from GitHub during installation. Yami is not available on
i386, needs Internet access in the live session, and is a heavier install
(roughly 0.7 GB of packages and dependencies in total, plus Yami binaries
and the `cliphist` clipboard helper downloaded from GitHub).

The choice is saved in `/etc/olddeb/desktop` (for example `DESKTOP=xfce` or
`DESKTOP=yami`); edit that file to switch between already-installed desktops,
then restart the session. For Yami, log in on tty1 and run `sway` (not
`startx`); its launcher (`Mod+Space`), settings (`Mod+S`), lock (`Mod+Escape`),
power menu (`Mod+Shift+E`) and terminal (`Mod+T` for kitty) are bound in
`~/.config/sway/config` (`Mod` is the Super/Windows key), and `~/.local/bin`
holds `yami`, `yami-shell`, `yami-agents` and `cliphist`. If `startx` is run
while `DESKTOP=yami`, it prints a hint and exits.

`Super+Space` opens the deshell launcher, right-clicking the desktop opens the
Openbox menu. Programs found in the launcher include Terminal, PCManFM and, on
the live medium, "Install OldDeb to disk". Log out by closing deshell, or switch
back to a text console with Ctrl+Alt+F2. These extra launcher and menu notes
describe the default Openbox + deshell desktop; the other desktops provide
their own launchers, panels and menus.

The deshell panel includes a **memory-pressure indicator** showing used RAM
and the zram compression ratio. It turns amber below 20% available memory and
red below 10% (earlyoom acts at 5%). Click it for the breakdown, the top
memory processes and a **Free Page Cache** button.

The launcher search is also a command palette: type `>` to see OldDeb commands
(`>wifi`, `>ssh`, `>ram`, `>status`, `>firewall`, `>persist`, `>presets`).
Without a default route the launcher shows **OFFLINE**, hides online-only
entries such as the app store and browsers, and puts the OldDeb Manual, Links2
and w3m first (their launcher entries start on the local copy of this manual).
On a weak Wi-Fi link they move to the top instead of being hidden. The console
prompt and MOTD use a restrained retro `OLDEB // 12` style.

The default file manager is **PCManFM**: open it from the launcher or run
`pcmanfm`. It is a small GTK file manager that stays usable on 256–512 MB.
From 12.4.5 the desktop also installs the helpers PCManFM needs, so the usual
file-manager features work without extra packages:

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

OldDeb installs every Debian locale (`locales-all`) and Noto fonts for Latin,
Greek, Cyrillic, Arabic, Hebrew, Armenian, Georgian, Indic, Southeast Asian and
other scripts, plus Noto CJK and colour emoji. IBus engines for Chinese,
Japanese, Korean, Indic and many other input methods start with the desktop.

Pick a language and keyboard layout:

```sh
sudo olddeb-language                 # menu of common languages
sudo olddeb-language de_DE.UTF-8 de  # or set both directly
olddeb-language --list               # every locale and XKB layout
olddeb-language --current
```

The installer asks for the language and keyboard too. Log out and log in again
(or reboot) after changing the locale; the keyboard layout applies immediately
inside a running X session. PCManFM, Openbox and the other GTK applications use
the translation shipped with their packages. Use `ibus-setup` to choose input
engines; Helium's own interface remains English.

## Settings

Start **Settings** from the launcher, or run `olddeb-settings` in a graphical
session. It has pages for:

- **Language** — every installed locale and XKB layout; same files as
  `olddeb-language`.
- **Appearance** — wallpaper, accent colour, panel position, height and font
  size. Saved to `~/.config/deshell/config.toml`; log out and back in to apply.
- **Display** — resolution and rotation for a connected screen, saved to
  `~/.config/olddeb/display.conf` and reapplied by the X session.
- **Network** — interface status, Wi-Fi scan and WPA/WPA2 or open connection.
  Passwords are passed to `wifi-connect` on stdin, not on the command line.
- **Date & Time** — time zone and automatic network time.
- **About** — OldDeb, Debian, kernel, CPU, memory, disk and project links.

System changes ask for authentication through PolicyKit (the lxpolkit agent).
A single page can be opened directly, for example `olddeb-settings display`.

## Network

```sh
ip -br a
sudo wifi-connect "SSID" "password"
sudo systemctl start ssh        # SSH is installed but off by default
```

## Control center: `olddeb`

`olddeb` is a small static binary (amd64 and i386, no runtime dependencies)
that gives the console a single control center:

```sh
olddeb                    # interactive dashboard (TUI on a terminal)
olddeb status [--json]    # architecture, memory/zram, firewall, persistence
olddeb mem                # memory details and top processes
sudo olddeb mem drop      # drop clean page cache (safe)
olddeb firewall list      # base default-deny rules, persistent and temporary allows
sudo olddeb firewall allow ssh --temp 30m
sudo olddeb firewall allow http
sudo olddeb firewall deny ssh
olddeb ssh status         # or: sudo olddeb ssh on | off
sudo olddeb persist-setup
olddeb preset list
```

The dashboard shows the architecture (i386/amd64, SSE2), zram compression,
allowed firewall ports and the persistence mode. Up/Down or `j`/`k` select a
service, Enter toggles its persistent firewall allow, `d` drops page cache, `s`
toggles SSH, `r` refreshes and `p` starts `persist-setup`. Read-only views work
as any user; changes need root (`sudo` or `pkexec olddeb`). Without a terminal
`olddeb` prints the plain status text.

## Firewall

Inbound connections are denied by default by `olddeb-firewall` (nftables).
Loopback, replies to outgoing connections, ping and DHCP are allowed. SSH is
installed but off, and stays closed until you allow it:

```sh
sudo olddeb ssh on                        # allow tcp/22 and start sshd
# or in two steps:
sudo olddeb firewall allow ssh            # persistent allow for tcp/22
sudo systemctl start ssh
```

`sudo olddeb firewall allow <service|port> [--temp 30m]` also accepts the
named services `http`, `https`, `dns`, `mdns`, `samba`, `cups`, `rsync`, `vnc`
and `rdp`, or raw ports such as `22`, `tcp/8080` or `udp/5353`. Persistent
rules live in `/etc/olddeb/firewall.allowed` and temporary rules in
`/run/olddeb-firewall.temp` (they expire on their own). `olddeb firewall list`
shows both, `sudo olddeb firewall deny <target>` removes them, and
`sudo systemctl reload olddeb-firewall` re-applies the ruleset. The base file
`/etc/olddeb/firewall.nft` stays the default-deny ruleset and normally needs
no edits.

## Presets

Hardware-revival presets are small files in `/usr/share/olddeb/presets/`.
`olddeb preset list` shows them, `olddeb preset info <name>` explains the
packages, services and firewall rules, and `sudo olddeb preset apply <name>`
applies one (`--dry-run` only prints the plan):

| Preset | For | Includes |
|---|---|---|
| `rescue` | failing disks and rescue work | smartmontools, testdisk, gddrescue, memtester, stress-ng, sleuthkit, cryptsetup, ntfs-3g, dosfstools, e2fsprogs, xfsprogs, btrfs-progs, exfatprogs, rsync |
| `writer` | minimal terminal, writing and retro development | wordgrinder, neovim, vim, tmux, mc, calcurse, newsboat, tig, git, gcc, make, gdb, python3, minicom, picocom, frotz |
| `lan` | home LAN node | Samba, CUPS, Avahi, rsync; enables `smbd`, `nmbd`, `avahi-daemon` and `cups`; allows `ssh`, `samba`, `cups` and `mdns` through the firewall |

## Updates

OldDeb components come from the OldDeb apt repository, already configured:

```sh
sudo apt update && sudo apt upgrade
```

`apt` installs new packages needed by an upgrade; `apt-get upgrade` does not,
so use `sudo apt upgrade` (not `apt-get upgrade`) if a release adds a package
such as PCManFM. If a newly installed application does not appear in the
launcher, restart the desktop session: deshell scans applications at startup.

The repository `Release` is signed by the OldDeb archive key:

```
OldDeb Archive Signing Key <olddeb@users.noreply.github.com>
Fingerprint: DC18 1961 AEEF C176 D809  917A 54A9 58D0 051A 5060
```

The keyring is at `/usr/share/keyrings/olddeb-archive-keyring.gpg` and
`/etc/apt/sources.list.d/olddeb.list` uses
`deb [signed-by=/usr/share/keyrings/olddeb-archive-keyring.gpg] https://qqqqr250.github.io/olddeb/repo ./`.
Check the installed key with
`gpg --show-keys --with-fingerprint /usr/share/keyrings/olddeb-archive-keyring.gpg`;
a copy is also published in the repository directory. On older systems run
`sudo olddeb-enable-repo` once to rewrite the sources line with `signed-by`.

Upgrading a live session runs in RAM: the 12.4.6 language packages install
about 750 MB, so give the live session about 2.5 GB. On an installed system the
packages go to disk, so 512 MB is still enough; install first if the live
upgrade runs out of space.

## Install to disk

On the live desktop, open **Install OldDeb to disk** from the launcher (or run
`olddeb-installer`). The graphical wizard asks for the target disk, computer
name, user password, language and keyboard layout, then shows a summary before
anything is written. It installs GRUB and shows the progress of each stage.
The same options — desktop environment, automatic desktop login, SSH and LUKS
encryption — are available in the wizard.

The desktop environment defaults to the included Openbox + deshell. Choosing
Xfce, LXDE, LXQt, MATE, Cinnamon, KDE Plasma or GNOME downloads it from Debian
during installation, so it needs Internet access in the live session. No
display manager is installed; the chosen session still starts through the tty1
autologin and `startx`. On amd64, Yami (Wayland on sway) is also offered; it
needs Internet access and more disk space, its shell is downloaded from GitHub
during installation, and it starts with `sway` instead of `startx`.

On the console, run:

```sh
sudo install-to-disk
```

The text installer asks the same questions in a terminal. Everything on the
target disk is erased. By default the installed system autologins `user` on
tty1 and starts the desktop; choose manual login to keep the text console.
`sudo` always asks for the password.

To encrypt the system, enable encryption in the wizard (or answer yes to the
LUKS question in the text installer). The installer creates a small
unencrypted `/boot` partition and puts the rest of the system in a LUKS2
container; GRUB loads the kernel from `/boot` and the initramfs asks for your
encryption passphrase at every boot. The passphrase is separate from the user
password. Encryption needs `cryptsetup` and `cryptsetup-initramfs`; the
installer offers to fetch them if the live medium does not already include
them, so this step needs network access on older media.

## Persistence

Create an ext4 partition labelled `persistence` with `/ union` in
`persistence.conf`; the command line already contains `persistence`, so
changes under `/` survive reboots. On the live medium you can let `olddeb`
prepare a USB stick or spare partition for you:

```sh
sudo olddeb persist-setup          # pick a device; formats it ext4 as 'persistence'
olddeb status                      # shows Persistence: active after a reboot
```

It erases the chosen device, writes `/persistence.conf`, and asks you to
reboot. `--device /dev/sdX` selects a device directly and `--dry-run` only
prints the plan.

## Fetch

`fetch` shows an animated 3D OldDeb logo with live system information. It is
included in `olddeb-base` 12.4.2, so a normal upgrade delivers it:

```sh
sudo apt update && sudo apt upgrade
fetch
```

`olddeb-fetch` is a small transitional package that keeps the old
`sudo apt install olddeb-fetch` command working; it just installs
`olddeb-base`. The logo is `/etc/fetch/logo.txt`; put your own ASCII art in
`~/.config/fetch/logo.txt` to override it. `fetch --help` lists the options
(`--frames`, `--duration`, `--size`, `--no-info`, ...).

## Low-RAM machines

zram (50 %, zstd), earlyoom and volatile journald are enabled. Check with
`sudo zramctl ; free -h`, the **memory indicator** on the deshell panel, or
`olddeb mem` (`sudo olddeb mem drop` frees clean page cache when memory is
tight).

## More

- https://qqqqr250.github.io/olddeb/
- https://github.com/qqqqr250/olddeb
