# Boot an installed MOTH OS straight into the desktop on tty1, and boot the
# dedicated MOTH OS TV live medium straight into Kodi (its /etc/moth/live-tv
# marker).
#
# The normal live session also autologins on tty1, but it has neither
# /etc/moth/installed nor /etc/moth/live-tv, so it stays on the text console.
# On an installed system Ctrl+Alt+F2 gives a console; logging out of deshell
# returns to the tty1 shell. Openbox/deshell and the X11 desktops (including
# MOTH TV) start with startx; Yami is a Wayland session and starts sway
# directly.
# Yami (and other per-user tools) install into ~/.local/bin; make them
# reachable in the login shell and the session it starts.
if [ -d "$HOME/.local/bin" ]; then
    case ":${PATH:-}:" in
        *":$HOME/.local/bin:"*) ;;
        *) export PATH="$HOME/.local/bin:$PATH" ;;
    esac
fi

# Sway and other wlroots compositors read the keyboard layout from
# XKB_DEFAULT_* in the environment. Take it from /etc/default/keyboard (the
# same file the console and X11 sessions use) so manual logins and Yami use
# the layout chosen at install time or with moth-language.
if [ -r /etc/default/keyboard ]; then
    XKB_DEFAULT_LAYOUT="$(sed -n 's/^XKBLAYOUT="\{0,1\}\([^"]*\)"\{0,1\}$/\1/p' /etc/default/keyboard 2>/dev/null | tail -n1)"
    [ -n "$XKB_DEFAULT_LAYOUT" ] || XKB_DEFAULT_LAYOUT=us
    export XKB_DEFAULT_LAYOUT
    XKB_DEFAULT_VARIANT="$(sed -n 's/^XKBVARIANT="\{0,1\}\([^"]*\)"\{0,1\}$/\1/p' /etc/default/keyboard 2>/dev/null | tail -n1)"
    export XKB_DEFAULT_VARIANT
    XKB_DEFAULT_OPTIONS="$(sed -n 's/^XKBOPTIONS="\{0,1\}\([^"]*\)"\{0,1\}$/\1/p' /etc/default/keyboard 2>/dev/null | tail -n1)"
    export XKB_DEFAULT_OPTIONS
    XKB_DEFAULT_MODEL="$(sed -n 's/^XKBMODEL="\{0,1\}\([^"]*\)"\{0,1\}$/\1/p' /etc/default/keyboard 2>/dev/null | tail -n1)"
    if [ -n "$XKB_DEFAULT_MODEL" ]; then
        export XKB_DEFAULT_MODEL
    fi
fi

MOTH_DESKTOP=deshell
if [ -r /etc/moth/desktop ]; then
    MOTH_DESKTOP="$(sed -n 's/^DESKTOP=//p' /etc/moth/desktop 2>/dev/null | head -n1)"
    [ -n "$MOTH_DESKTOP" ] || MOTH_DESKTOP=deshell
fi

if [ -z "${MOTH_NO_AUTOSTART:-}" ] &&
   [ -z "${DISPLAY:-}" ] && [ -z "${WAYLAND_DISPLAY:-}" ] &&
   [ -z "${SWAYSOCK:-}" ] &&
   [ "$(id -u)" -ne 0 ] &&
   { [ -e /etc/moth/installed ] || [ -e /etc/moth/live-tv ]; } &&
   [ "$(tty 2>/dev/null)" = /dev/tty1 ]; then
    if [ "$MOTH_DESKTOP" = yami ]; then
        if command -v sway >/dev/null 2>&1; then
            export XDG_SESSION_TYPE=wayland
            export XDG_CURRENT_DESKTOP=sway
            export XDG_SESSION_DESKTOP=sway
            export MOZ_ENABLE_WAYLAND=1
            if [ -z "${XDG_RUNTIME_DIR:-}" ] && [ -d "/run/user/$(id -u)" ]; then
                export XDG_RUNTIME_DIR="/run/user/$(id -u)"
            fi
            # dbus-user-session provides the systemd user bus here; use it so
            # xdg-desktop-portal, yami-agents and systemctl --user share one
            # bus. Fall back to a private bus if it is not running.
            if [ -z "${DBUS_SESSION_BUS_ADDRESS:-}" ] &&
               [ -S "${XDG_RUNTIME_DIR:-/nonexistent}/bus" ]; then
                export DBUS_SESSION_BUS_ADDRESS="unix:path=$XDG_RUNTIME_DIR/bus"
            fi
            if [ -z "${DBUS_SESSION_BUS_ADDRESS:-}" ] &&
               command -v dbus-run-session >/dev/null 2>&1; then
                dbus-run-session -- sway
            else
                sway
            fi
        else
            echo "MOTH OS: Yami needs sway, but sway is not installed." >&2
        fi
    else
        startx
    fi
fi
unset MOTH_DESKTOP
