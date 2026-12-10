#!/usr/bin/env bash
# setup.sh: set up dotfiles on a new Linux or macOS machine (x86_64 or arm64, Raspberry Pi 5 included).
# Windows: use setup.ps1. The steps are explained in SETUP.md.
#
# It runs before the repo is cloned, so it is standalone. Download it, read it, then run it:
#   curl -fsSLO https://raw.githubusercontent.com/rtonneau/dotfiles/main/setup.sh
#   bash setup.sh --dry-run
#
# Usage: setup.sh [--dry-run] [--repo <url>] [--overlay <url> | --git-name <name> --git-email <email>]
#                 [--vscode | --no-vscode] [--dev-dir <path>] [--skip-packages] [--skip-bootstrap]
#
#   1. Packages   installs what is missing: git, Python 3.10+, Node.js 18+, and VS Code
#                 (default: on macOS, and on Linux when a desktop session is running; never on a
#                 headless Raspberry Pi). Uses brew (macOS), apt, dnf or pacman, with sudo on Linux.
#   2. Clone      clones --repo (default: the original repo; use your fork) to ~/dotfiles, and adds
#                 the original as the `upstream` remote. An existing ~/dotfiles is left alone.
#   3. Overlay    the Private overlay (~/dotfiles-private, or $DOTFILES_PRIVATE): clones --overlay,
#                 or creates it with git/.gitconfig.local holding --git-name and --git-email.
#                 An existing overlay is left alone (only a missing .gitconfig.local is added).
#   4. Bootstrap  runs bootstrap.sh (links the configs), then `machine set --dev-dir` when given.
#
#   --dry-run          print what would happen; change nothing (bootstrap runs with --dry-run)
#   --skip-packages    do not install packages (only check them)
#   --skip-bootstrap   stop after step 3
#
# Never deletes a file. Exit codes: 0 ok, 1 a step failed, 2 refused (bad arguments, unsupported OS).
# Test hooks: SETUP_UNAME_S, SETUP_UNAME_M (instead of uname -s / -m), SETUP_MODEL_FILE (instead of
# /proc/device-tree/model), SETUP_PKG (brew|apt|dnf|pacman: skip package-manager detection).

set -uo pipefail

UPSTREAM="https://github.com/rtonneau/dotfiles"
FAILED=0

tag() { printf '  [%s] %s\n' "$1" "$2"; }
fail() { tag FAIL "$1"; FAILED=$((FAILED + 1)); }
refuse() { printf '\n[Refused] %s\n' "$1" >&2; exit 2; }
section() { printf '\n[%s]\n' "$1"; }

# ─── Arguments ──────────────────────────────────────────────────────
DRY=0 REPO="$UPSTREAM" OVERLAY_URL="" GIT_NAME="" GIT_EMAIL="" VSCODE=auto DEV_DIR_ARG=""
SKIP_PKG=0 SKIP_BOOT=0
need() { [ $# -ge 2 ] && [ -n "$2" ] || refuse "$1 needs a value."; }
while [ $# -gt 0 ]; do
    case "$1" in
        --dry-run)        DRY=1 ;;
        --repo)           need "$@"; REPO="$2"; shift ;;
        --overlay)        need "$@"; OVERLAY_URL="$2"; shift ;;
        --git-name)       need "$@"; GIT_NAME="$2"; shift ;;
        --git-email)      need "$@"; GIT_EMAIL="$2"; shift ;;
        --vscode)         VSCODE=yes ;;
        --no-vscode)      VSCODE=no ;;
        --dev-dir)        need "$@"; DEV_DIR_ARG="$2"; shift ;;
        --skip-packages)  SKIP_PKG=1 ;;
        --skip-bootstrap) SKIP_BOOT=1 ;;
        -h|--help)        sed -n '2,29p' "$0" | sed 's/^# \{0,1\}//'; exit 0 ;;
        *)                refuse "unknown argument: $1 (see setup.sh --help)" ;;
    esac
    shift
done
[ -n "$OVERLAY_URL" ] && { [ -n "$GIT_NAME" ] || [ -n "$GIT_EMAIL" ]; } \
    && refuse "--overlay and --git-name/--git-email cannot be combined: the cloned overlay holds the identity."
{ [ -n "$GIT_NAME" ] && [ -z "$GIT_EMAIL" ]; } || { [ -z "$GIT_NAME" ] && [ -n "$GIT_EMAIL" ]; } \
    && refuse "--git-name and --git-email go together."

# Runs a command, or prints it under --dry-run.
run() {
    if [ "$DRY" = 1 ]; then tag WOULD "$*"; return 0; fi
    tag RUN "$*"
    "$@"
}

# ─── Platform ───────────────────────────────────────────────────────
section Platform
UNAME_S="${SETUP_UNAME_S:-$(uname -s)}"
UNAME_M="${SETUP_UNAME_M:-$(uname -m)}"
case "$UNAME_S" in
    Linux*)               OS=linux ;;
    Darwin*)              OS=mac ;;
    MINGW*|MSYS*|CYGWIN*) refuse "this is Windows: run setup.ps1 from PowerShell instead." ;;
    *)                    refuse "unsupported OS '$UNAME_S'; expected Linux or macOS." ;;
esac
case "$UNAME_M" in
    x86_64|amd64)  ARCH=x64 ;;
    aarch64|arm64) ARCH=arm64 ;;
    armv6l|armv7l) ARCH=arm32 ;;
    *)             ARCH="$UNAME_M" ;;
esac
MODEL=""
MODEL_FILE="${SETUP_MODEL_FILE:-/proc/device-tree/model}"
if [ "$OS" = linux ] && [ -r "$MODEL_FILE" ]; then
    MODEL="$(tr -d '\0' < "$MODEL_FILE")"
fi
tag OK "$OS $ARCH${MODEL:+ ($MODEL)}"
case "$MODEL" in Raspberry\ Pi*) IS_PI=1 ;; *) IS_PI=0 ;; esac
if [ "$ARCH" = arm32 ]; then
    tag WARN "32-bit ARM: recent Node.js and VS Code builds need arm64. On a Raspberry Pi, install the 64-bit Raspberry Pi OS."
fi

if [ "$VSCODE" = auto ]; then
    if [ "$OS" = mac ]; then VSCODE=yes
    elif [ -n "${DISPLAY:-}${WAYLAND_DISPLAY:-}" ]; then VSCODE=yes
    else VSCODE=no; fi
    [ "$VSCODE" = no ] && tag SKIP "VS Code: no desktop session (pass --vscode to install it anyway)"
fi

# ─── Packages ───────────────────────────────────────────────────────
section Packages
PKG="${SETUP_PKG:-}"
if [ -z "$PKG" ]; then
    if [ "$OS" = mac ]; then command -v brew >/dev/null 2>&1 && PKG=brew
    elif command -v apt-get >/dev/null 2>&1; then PKG=apt
    elif command -v dnf >/dev/null 2>&1; then PKG=dnf
    elif command -v pacman >/dev/null 2>&1; then PKG=pacman
    fi
fi

version_major_minor() {  # prints "<major> <minor>" of the first x.y in the output of "$@"
    "$@" 2>/dev/null | grep -oE '[0-9]+\.[0-9]+' | head -n1 | tr '.' ' '
}
have_git() { command -v git >/dev/null 2>&1; }
have_python() {
    local v; v="$(version_major_minor python3 --version)" || return 1
    set -- $v; [ $# -eq 2 ] && { [ "$1" -gt 3 ] || { [ "$1" -eq 3 ] && [ "$2" -ge 10 ]; }; }
}
have_node() {
    local v; v="$(version_major_minor node --version)" || return 1
    set -- $v; [ $# -eq 2 ] && [ "$1" -ge 18 ]
}
have_code() { command -v code >/dev/null 2>&1; }

MISSING=""
have_git    && tag OK "git"                 || MISSING="$MISSING git"
have_python && tag OK "python3 >= 3.10"     || MISSING="$MISSING python"
have_node   && tag OK "node >= 18"          || MISSING="$MISSING node"
if [ "$VSCODE" = yes ]; then have_code && tag OK "VS Code" || MISSING="$MISSING vscode"; fi

# Package names per manager, for one missing tool.
packages_for() {
    case "$PKG:$1" in
        brew:git) echo git ;;          brew:python) echo python ;;      brew:node) echo node ;;
        apt:git) echo git ;;           apt:python) echo "python3 python3-venv python3-pip" ;;
        apt:node) echo "nodejs npm" ;; apt:vscode) echo code ;;
        dnf:git) echo git ;;           dnf:python) echo "python3 python3-pip" ;;
        dnf:node) echo "nodejs npm" ;; dnf:vscode) echo code ;;
        pacman:git) echo git ;;        pacman:python) echo "python python-pip" ;;
        pacman:node) echo "nodejs npm" ;; pacman:vscode) echo code ;;
    esac
}

SUDO=""
[ "$OS" = linux ] && [ "$(id -u)" != 0 ] && SUDO=sudo

if [ -z "$MISSING" ]; then
    tag SKIP "nothing to install"
elif [ "$SKIP_PKG" = 1 ]; then
    tag WARN "missing:$MISSING (--skip-packages: install them yourself)"
elif [ -z "$PKG" ]; then
    if [ "$OS" = mac ]; then
        fail "Homebrew is not installed: see https://brew.sh, then rerun. Missing:$MISSING"
    else
        fail "no supported package manager (apt, dnf, pacman). Install by hand:$MISSING"
    fi
else
    PKGS=""
    for tool in $MISSING; do
        [ "$PKG:$tool" = brew:vscode ] && continue
        p="$(packages_for "$tool")"
        if [ -z "$p" ]; then fail "no $PKG package known for $tool"; else PKGS="$PKGS $p"; fi
    done
    case " $MISSING " in *" vscode "*)
        if [ "$PKG" = apt ] && command -v apt-cache >/dev/null 2>&1 \
            && ! apt-cache show code >/dev/null 2>&1; then
            # Raspberry Pi OS ships `code`; Debian and Ubuntu need Microsoft's apt repo first.
            tag WARN "VS Code is not in your apt sources: add Microsoft's repo (https://code.visualstudio.com/docs/setup/linux), then rerun."
            PKGS="$(printf '%s' "$PKGS" | sed 's/ code//')"
        fi ;;
    esac
    ok=0
    case "$PKG" in
        brew)
            [ -n "$PKGS" ] && { run brew install $PKGS || ok=1; }
            case " $MISSING " in *" vscode "*) run brew install --cask visual-studio-code || ok=1 ;; esac ;;
        apt)    [ -n "$PKGS" ] && { run $SUDO apt-get update && run $SUDO apt-get install -y $PKGS || ok=1; } ;;
        dnf)    [ -n "$PKGS" ] && { run $SUDO dnf install -y $PKGS || ok=1; } ;;
        pacman) [ -n "$PKGS" ] && { run $SUDO pacman -S --needed --noconfirm $PKGS || ok=1; } ;;
        *)      refuse "SETUP_PKG='$PKG' is not one of brew, apt, dnf, pacman." ;;
    esac
    [ "$ok" = 0 ] || fail "the $PKG install failed (see above)"
    if [ "$DRY" = 0 ]; then
        have_git    || fail "git is still missing"
        have_python || tag WARN "Python 3.10+ is still missing: the Managers (ai, machine, homerepo, ...) need it."
        have_node   || tag WARN "Node.js 18+ is still missing (your distribution's version may be older): install it from https://nodejs.org or with nvm. Needed by the Claude Code plugins and the tests."
    fi
fi

# ─── Clone ──────────────────────────────────────────────────────────
section Clone
DOT="$HOME/dotfiles"
if [ -d "$DOT/.git" ]; then
    tag SKIP "$DOT already exists (not pulled)"
elif [ -e "$DOT" ]; then
    fail "$DOT exists but is not a git repo: move it away and rerun"
elif ! have_git && [ "$DRY" = 0 ]; then
    fail "git is missing: cannot clone"
else
    run git clone "$REPO" "$DOT" || fail "git clone $REPO failed"
    if [ "${REPO%.git}" != "$UPSTREAM" ]; then
        run git -C "$DOT" remote add upstream "$UPSTREAM" || fail "could not add the upstream remote"
    fi
fi

# ─── Overlay ────────────────────────────────────────────────────────
section Overlay
OVL="${DOTFILES_PRIVATE:-$HOME/dotfiles-private}"
LOCAL_CFG="$OVL/git/.gitconfig.local"
# git/.gitconfig sets core.editor to `code --wait`. Without VS Code, .gitconfig.local needs another
# editor, or `git commit` fails. In a dry run, a VS Code that would be installed counts as present.
GIT_EDITOR_FALLBACK=""
if ! have_code && { [ "$VSCODE" = no ] || [ "$DRY" = 0 ]; }; then
    if [ "$OS" = mac ] || command -v nano >/dev/null 2>&1; then GIT_EDITOR_FALLBACK=nano
    else GIT_EDITOR_FALLBACK=vi; fi
fi
EDITOR_WRITTEN=0
write_identity() {
    local what="user.name, user.email"
    [ -n "$GIT_EDITOR_FALLBACK" ] && what="$what, core.editor = $GIT_EDITOR_FALLBACK (no VS Code)"
    EDITOR_WRITTEN=1
    if [ "$DRY" = 1 ]; then tag WOULD "write $LOCAL_CFG ($what)"; return 0; fi
    mkdir -p "$OVL/git" && {
        printf '[user]\n\tname = %s\n\temail = %s\n' "$GIT_NAME" "$GIT_EMAIL"
        [ -z "$GIT_EDITOR_FALLBACK" ] || printf '[core]\n\teditor = %s\n' "$GIT_EDITOR_FALLBACK"
    } > "$LOCAL_CFG" && tag OK "wrote $LOCAL_CFG ($what)"
}
commit_identity() {
    run git -C "$OVL" add git/.gitconfig.local \
        && run git -C "$OVL" -c user.name="$GIT_NAME" -c user.email="$GIT_EMAIL" commit -q -m "chore: git identity"
}
if [ -n "$OVERLAY_URL" ]; then
    if [ -e "$OVL" ]; then tag SKIP "$OVL already exists (not cloned again)"
    else run git clone "$OVERLAY_URL" "$OVL" || fail "git clone $OVERLAY_URL failed"; fi
elif [ -n "$GIT_NAME" ]; then
    if [ -f "$OVL/git/.gitconfig.local" ]; then
        tag SKIP "$OVL/git/.gitconfig.local already exists (left as is)"
    else
        if [ -d "$OVL/.git" ]; then tag SKIP "$OVL already exists"
        elif [ -e "$OVL" ]; then fail "$OVL exists but is not a git repo"
        else run git init -q "$OVL" || fail "git init $OVL failed"; fi
        [ "$FAILED" = 0 ] && { { write_identity && commit_identity; } || fail "could not write the identity in $OVL"; }
    fi
else
    if [ -e "$OVL" ]; then tag SKIP "$OVL exists"
    else tag SKIP "no overlay (pass --overlay <url>, or --git-name and --git-email to create one; see SETUP.md)"; fi
fi
# A .gitconfig.local this run did not write (cloned, kept, or none): never edited, only checked.
if [ -n "$GIT_EDITOR_FALLBACK" ] && [ "$EDITOR_WRITTEN" = 0 ] \
    && [ -z "$(git config --file "$LOCAL_CFG" core.editor 2>/dev/null)" ] \
    && [ -z "$(git config --file "$HOME/.gitconfig.local" core.editor 2>/dev/null)" ]; then
    tag WARN "no VS Code, and git's editor is 'code --wait': add '[core] editor = $GIT_EDITOR_FALLBACK' to $LOCAL_CFG (or ~/.gitconfig.local)"
fi

# ─── Bootstrap ──────────────────────────────────────────────────────
section Bootstrap
if [ "$SKIP_BOOT" = 1 ]; then
    tag SKIP "bootstrap (--skip-bootstrap)"
elif [ "$FAILED" != 0 ]; then
    tag SKIP "bootstrap: an earlier step failed; fix it and rerun setup.sh"
elif [ ! -f "$DOT/bootstrap.sh" ]; then
    tag WOULD "bash $DOT/bootstrap.sh (after the clone)"
    [ -n "$DEV_DIR_ARG" ] && tag WOULD "$DOT/bin/machine set --dev-dir $DEV_DIR_ARG"
else
    if [ "$DRY" = 1 ]; then bash "$DOT/bootstrap.sh" --dry-run; else bash "$DOT/bootstrap.sh"; fi
    code=$?
    [ "$code" = 0 ] || fail "bootstrap.sh exited with $code"
    if [ -n "$DEV_DIR_ARG" ]; then
        if [ "$DRY" = 1 ]; then "$DOT/bin/machine" set --dev-dir "$DEV_DIR_ARG" --dry-run
        else "$DOT/bin/machine" set --dev-dir "$DEV_DIR_ARG"; fi || fail "machine set failed"
    fi
fi

# ─── Summary ────────────────────────────────────────────────────────
echo
if [ "$FAILED" = 0 ]; then
    if [ "$DRY" = 1 ]; then echo "Dry run done: nothing was changed. Rerun without --dry-run to apply."
    else echo "Setup done. Restart your terminal (and VS Code), then follow steps 6-8 of SETUP.md."; fi
    exit 0
fi
echo "Setup finished with $FAILED failure(s): see the [FAIL] lines above."
exit 1
