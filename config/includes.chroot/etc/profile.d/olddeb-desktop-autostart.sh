# Boot an installed OldDeb straight into the desktop on tty1.
#
# The live session also autologins on tty1, but it has no
# /etc/olddeb/installed marker, so it stays on the text console. On an
# installed system Ctrl+Alt+F2 gives a console; logging out of deshell returns
# to the tty1 shell. Openbox/deshell and the X11 desktops start with startx;
# Yami is a Wayland session and starts sway directly.
# Yami (and other per-user tools) install into ~/.local/bin; make them
# reachable in the login shell and the session it starts.
if [ -d "$HOME/.local/bin" ]; then
    case ":${PATH:-}:" in
        *":$HOME/.local/bin:"*) ;;
        *) export PATH="$HOME/.local/bin:$PATH" ;;
    esac
fi

OLDEB_DESKTOP=deshell
if [ -r /etc/olddeb/desktop ]; then
    OLDEB_DESKTOP="$(sed -n 's/^DESKTOP=//p' /etc/olddeb/desktop 2>/dev/null | head -n1)"
    [ -n "$OLDEB_DESKTOP" ] || OLDEB_DESKTOP=deshell
fi

if [ -z "${OLDEB_NO_AUTOSTART:-}" ] &&
   [ -z "${DISPLAY:-}" ] && [ -z "${WAYLAND_DISPLAY:-}" ] &&
   [ -z "${SWAYSOCK:-}" ] &&
   [ "$(id -u)" -ne 0 ] &&
   [ -e /etc/olddeb/installed ] &&
   [ "$(tty 2>/dev/null)" = /dev/tty1 ]; then
    if [ "$OLDEB_DESKTOP" = yami ]; then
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
            echo "OldDeb: Yami needs sway, but sway is not installed." >&2
        fi
    else
        startx
    fi
fi
unset OLDEB_DESKTOP
