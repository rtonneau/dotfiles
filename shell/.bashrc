# ─── SSH Agent ────────────────────────────────────────────
env=~/.ssh/agent.env

agent_load_env () { test -f "$env" && . "$env" >| /dev/null ; }
agent_start ()    { ssh-agent >| "$env"; . "$env" >| /dev/null; }
agent_add_keys () {
    # Add all keys that exist on this machine
    for key in ~/.ssh/id_ed25519 ~/.ssh/id_ed25519_*; do
        case "$key" in *.pub) continue ;; esac
        [ -f "$key" ] && ssh-add "$key"
    done
}

# With shell/systemd/ssh-agent.service running, use its fixed socket so shells
# and services (t3code) share one agent. Otherwise start an agent as before.
systemdAgentSocket="${XDG_RUNTIME_DIR:-/run/user/$(id -u)}/ssh-agent.socket"
if [ -S "$systemdAgentSocket" ]; then
    export SSH_AUTH_SOCK="$systemdAgentSocket"
    ssh-add -l >| /dev/null 2>&1 || agent_add_keys
    # Reminder: services (git push from agent sessions) need the key unlocked
    case $- in
        *i*) ssh-add -l >| /dev/null 2>&1 \
                 || echo "ssh-agent has no key. Unlock it once per boot: ssh-add" >&2 ;;
    esac
else
    agent_load_env
    if ! ssh-add -l >| /dev/null 2>&1; then
        agent_start
        agent_add_keys
    fi
fi

# ─── Dev env file (Linux/macOS): DEV_DIR, written by `machine set` ─
devEnvFile="${XDG_CONFIG_HOME:-$HOME/.config}/dotfiles/dev-env.sh"
[ -f "$devEnvFile" ] && . "$devEnvFile"
unset devEnvFile

# ─── Per-OS setup: Git SSH (Windows), bin/ PATH (Linux/macOS) ─
case "$(uname -s)" in
    MINGW*|MSYS*|CYGWIN*)
        export GIT_SSH="C:/Windows/System32/OpenSSH/ssh.exe"
        ;;
    *)
        # Manager launchers (ai, homerepo, machine, g4, gitx, ocr) for Linux and macOS
        dotfilesBin="$HOME/dotfiles/bin"
        if [ -d "$dotfilesBin" ]; then
            case ":$PATH:" in
                *":$dotfilesBin:"*) ;;
                *) PATH="$dotfilesBin:$PATH" ;;
            esac
        fi
        unset dotfilesBin
        ;;
esac

# ─── Projects by name, from anywhere (see `homerepo find --help`) ─
#   p                          cd to $DEV_DIR, or ~/projects (HOMEREPO folder) when DEV_DIR is unset
#   p dotfiles                 cd to the project
#   inp dotfiles gitx clean     run a command in the project, then come back
#   homerepo find --refresh    rescan $DEV_DIR after adding a repo
p() {
    local dir
    if [ $# -eq 0 ]; then
        if [ -n "${DEV_DIR:-}" ]; then cd "$DEV_DIR"; return; fi
        [ -d "$HOME/projects" ] || { echo "p: DEV_DIR is not set and ~/projects does not exist (create it with homerepo setup ~/projects)" >&2; return 1; }
        cd "$HOME/projects"
        return
    fi
    dir="$(homerepo find "$1")" && cd "$dir"
}

inp() {
    local dir
    [ $# -ge 2 ] || { echo "usage: inp <project> <command...>" >&2; return 2; }
    dir="$(homerepo find "$1")" || return 1
    shift
    (cd "$dir" && "$@")
}

# Stage all, commit and push the current branch (see scripts/managers/gitx.py)
alias gpq='gitx push'

_dotfiles_projects() {
    [ "$COMP_CWORD" -eq 1 ] || return 0
    local names
    names="$(homerepo find --list 2>/dev/null | cut -f1 | sort -u)"
    COMPREPLY=($(compgen -W "$names" -- "${COMP_WORDS[1]}"))
}
complete -F _dotfiles_projects p
complete -o default -F _dotfiles_projects inp
