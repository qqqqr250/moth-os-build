# MOTH OS retro prompt for interactive login shells (tty login, xterm -ls).
#
# /etc/profile.d is sourced before ~/.bashrc, which sets Debian's default
# PS1. Bash's PROMPT_COMMAND re-applies the MOTH OS prompt right before each
# command, so the look survives ~/.bashrc without editing the user's files.

[ -n "${PS1:-}" ] || return 0 2>/dev/null || exit 0

if [ -n "${BASH_VERSION:-}" ]; then
    if [ "$(id -u)" -eq 0 ]; then
        _moth_who='\[\e[0;31m\]\u@\h'
    else
        _moth_who='\[\e[0;32m\]\u@\h'
    fi
    _moth_prompt() {
        local rc=$?
        PS1="${_moth_who}\[\e[0m\]:\[\e[0;33m\]\w\[\e[0m\] \$ "
        return "$rc"
    }
    case "${PROMPT_COMMAND:-}" in
        *_moth_prompt*) ;;
        "") PROMPT_COMMAND=_moth_prompt ;;
        *) PROMPT_COMMAND="_moth_prompt; ${PROMPT_COMMAND}" ;;
    esac
    _moth_prompt
else
    PS1='MOTH \u@\h:\w \$ '
fi
