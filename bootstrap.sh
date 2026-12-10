#!/usr/bin/env bash
# ~/dotfiles/bootstrap.sh
#
# Links this repo's config files into your home folder. On Linux and macOS
# ~/.bashrc is kept and gets one line that sources shell/.bashrc instead.
#
# Usage: bootstrap.sh [--dry-run | --restore] [--home <dir>]
#   (no flags)  apply: move existing files to ~/.dotfiles-backup/<timestamp>/, then link
#   --dry-run   show what apply would do; change nothing
#   --restore   undo the latest run that backed something up, and remove the .bashrc hook
#   --home      use another home folder (for tests); skips the Python check and the
#               Claude Code and Codex setup (`ai claude setup`, `ai codex setup`)
#
# On Windows (Git Bash) creating symlinks needs Developer Mode or an admin shell.
# Exit codes: 0 ok, 1 at least one target failed, 2 refused (preflight or bad arguments).

set -uo pipefail

# ─── Output ─────────────────────────────────────────────────────────
LINKED=0 SKIPPED=0 BACKED_UP=0 RESTORED=0 FAILED=0
EXIT_CODE=0

tag() { printf '  [%s] %s\n' "$1" "$2"; }
fail() { tag FAIL "$1: $2"; FAILED=$((FAILED + 1)); }
refuse() { printf '\n[Refused] %s\n' "$1" >&2; exit 2; }

# ─── Arguments ──────────────────────────────────────────────────────
MODE=apply
TEST_HOME=""
while [ $# -gt 0 ]; do
    case "$1" in
        --dry-run) [ "$MODE" = apply ] || refuse "--dry-run and --restore cannot be combined."; MODE=dry-run ;;
        --restore) [ "$MODE" = apply ] || refuse "--dry-run and --restore cannot be combined."; MODE=restore ;;
        --home)    [ $# -ge 2 ] || refuse "--home needs a directory."; TEST_HOME="$2"; shift ;;
        *)         refuse "unknown argument: $1 (usage: bootstrap.sh [--dry-run | --restore] [--home <dir>])" ;;
    esac
    shift
done

# ─── Platform ───────────────────────────────────────────────────────
case "$(uname -s)" in
    Linux*)               MACHINE=linux ;;
    Darwin*)              MACHINE=mac ;;
    MINGW*|MSYS*|CYGWIN*) MACHINE=windows ;;
    *)                    refuse "unsupported OS '$(uname -s)'; expected Linux, macOS or Git Bash on Windows." ;;
esac
# Make ln -s fail instead of silently copying when Windows refuses a symlink.
[ "$MACHINE" = windows ] && export MSYS=winsymlinks:nativestrict

# Windows and default macOS filesystems ignore case when comparing paths.
lower() { if [ "$MACHINE" = linux ]; then printf '%s' "$1"; else printf '%s' "$1" | tr '[:upper:]' '[:lower:]'; fi; }

# ─── Paths ──────────────────────────────────────────────────────────
real_path() {
    # Follows symlinks in the file and its folders, so a link reached through
    # a junction or a different spelling compares equal to the real file.
    local p="$1" t d
    while [ -L "$p" ]; do
        t="$(readlink "$p")"
        case "$t" in /*) p="$t" ;; *) p="$(dirname "$p")/$t" ;; esac
    done
    if d="$(cd "$(dirname "$p")" 2>/dev/null && pwd -P)"; then
        printf '%s/%s' "${d%/}" "$(basename "$p")"
    else
        printf '%s' "$p"
    fi
}

same_path() { [ "$(lower "$(real_path "$1")")" = "$(lower "$(real_path "$2")")" ]; }

symlinks_work() {
    local dir ok=1
    dir="$(mktemp -d)" || return 1
    echo probe > "$dir/src"
    ln -s "$dir/src" "$dir/link" 2>/dev/null && [ -L "$dir/link" ] && ok=0
    rm -rf "$dir"
    return $ok
}

# ─── Backups ────────────────────────────────────────────────────────
MANIFEST_HEADER="# dotfiles backup manifest v1 (bootstrap.sh)"
BACKUP_DIR=""

ensure_backup_dir() {
    # Created on the first backup of a run, so runs that back nothing up leave no folder.
    [ -n "$BACKUP_DIR" ] && return 0
    local stamp dir n=2
    stamp="$(date +%Y%m%d-%H%M%S)"
    dir="$BACKUP_ROOT/$stamp"
    while [ -e "$dir" ] || [ -L "$dir" ]; do dir="$BACKUP_ROOT/$stamp-$n"; n=$((n + 1)); done
    mkdir -p "$dir" && printf '%s\n' "$MANIFEST_HEADER" > "$dir/manifest.txt" || return 1
    BACKUP_DIR="$dir"
}

backup_path() {
    # Mirror the target's place under home; anything outside home goes under _abs/.
    case "$1" in
        "$USER_HOME"/*) printf '%s/%s' "$BACKUP_DIR" "${1#"$USER_HOME"/}" ;;
        *)              printf '%s/_abs%s' "$BACKUP_DIR" "$1" ;;
    esac
}

remove_manifest_line() {
    local manifest="$BACKUP_DIR/manifest.txt"
    grep -vxF "$(printf '%s\t%s' "$1" "$2")" "$manifest" > "$manifest.tmp"
    mv "$manifest.tmp" "$manifest"
}

# ─── Link ───────────────────────────────────────────────────────────
target_state() {
    if [ -L "$1" ]; then
        if same_path "$1" "$2"; then echo linked; else echo other-link; fi
    elif [ -d "$1" ]; then echo directory
    elif [ -e "$1" ]; then echo file
    else echo missing
    fi
}

link_one() {
    local source="$1" target="$2" state backup=""
    case "$source" in /*) ;; *) source="$REPO_DIR/$source" ;; esac
    state="$(target_state "$target" "$source")"
    case "$state" in
        linked)    tag SKIP "$target (already linked)"; SKIPPED=$((SKIPPED + 1)); return 0 ;;
        directory) fail "$target" "is a directory; move it away and rerun"; return 1 ;;
    esac
    if [ "$MODE" = dry-run ]; then
        if [ "$state" != missing ]; then tag "WOULD BACKUP" "$target"; BACKED_UP=$((BACKED_UP + 1)); fi
        tag "WOULD LINK" "$target -> $source"
        LINKED=$((LINKED + 1))
        return 0
    fi

    if [ "$state" != missing ]; then
        ensure_backup_dir || { fail "$target" "cannot create a backup folder under $BACKUP_ROOT"; return 1; }
        backup="$(backup_path "$target")"
        if ! { mkdir -p "$(dirname "$backup")" && mv "$target" "$backup"; }; then
            fail "$target" "could not move it to $backup; nothing changed"
            return 1
        fi
        printf '%s\t%s\n' "$target" "$backup" >> "$BACKUP_DIR/manifest.txt"
        tag BACKUP "$target -> $backup"
        BACKED_UP=$((BACKED_UP + 1))
    fi
    if mkdir -p "$(dirname "$target")" && ln -s "$source" "$target"; then
        tag LINK "$target -> $source"
        LINKED=$((LINKED + 1))
        return 0
    fi
    if [ -n "$backup" ] && [ ! -e "$target" ] && [ ! -L "$target" ] && mv "$backup" "$target"; then
        remove_manifest_line "$target" "$backup"
        fail "$target" "could not create the link; original moved back"
    else
        fail "$target" "could not create the link"
    fi
    return 1
}

# ─── .bashrc hook (Linux, macOS) ────────────────────────────────────
# The distro's ~/.bashrc carries the prompt, history and completion, so it
# stays and sources ours instead of being replaced.
BASHRC_HOOK='[ -f ~/dotfiles/shell/.bashrc ] && . ~/dotfiles/shell/.bashrc  # dotfiles'

hook_bashrc() {
    local target="$USER_HOME/.bashrc"
    if [ -L "$target" ] && same_path "$target" "$REPO_DIR/shell/.bashrc"; then
        tag SKIP "$target (already linked)"; SKIPPED=$((SKIPPED + 1)); return 0
    fi
    if [ -f "$target" ] && grep -qxF "$BASHRC_HOOK" "$target"; then
        tag SKIP "$target (already hooked)"; SKIPPED=$((SKIPPED + 1)); return 0
    fi
    if [ "$MODE" = dry-run ]; then
        tag "WOULD HOOK" "$target (append: $BASHRC_HOOK)"; LINKED=$((LINKED + 1)); return 0
    fi
    # Add a newline first only if the file lacks a final one, so unhook restores it byte for byte.
    if { [ ! -s "$target" ] || [ -z "$(tail -c1 "$target")" ] || echo >> "$target"; } \
        && printf '%s\n' "$BASHRC_HOOK" >> "$target"; then
        tag HOOK "$target (sources shell/.bashrc)"; LINKED=$((LINKED + 1))
    else
        fail "$target" "could not append the hook line"
    fi
}

unhook_bashrc() {
    local target="$USER_HOME/.bashrc"
    [ -f "$target" ] && [ ! -L "$target" ] && grep -qxF "$BASHRC_HOOK" "$target" || return 0
    if grep -vxF "$BASHRC_HOOK" "$target" > "$target.tmp" && cat "$target.tmp" > "$target"; then
        rm -f "$target.tmp"; tag UNHOOK "$target"; RESTORED=$((RESTORED + 1))
    else
        rm -f "$target.tmp"; fail "$target" "could not remove the hook line"
    fi
}

# ─── Restore ────────────────────────────────────────────────────────
restore_last() {
    local dirs=() d chosen="" manifest target backup repo_real all_restored=1
    for d in "$BACKUP_ROOT"/*/; do [ -d "$d" ] && dirs+=("${d%/}"); done
    if [ ${#dirs[@]} -gt 0 ]; then
        while IFS= read -r d; do
            case "$d" in *.restored) continue ;; esac
            manifest="$d/manifest.txt"
            [ -f "$manifest" ] || continue
            [ "$(head -n 1 "$manifest")" = "$MANIFEST_HEADER" ] || continue
            [ "$(grep -vc '^#' "$manifest")" -gt 0 ] || continue
            chosen="$d"
            break
        done < <(printf '%s\n' "${dirs[@]}" | sort -r)
    fi
    if [ -z "$chosen" ]; then
        echo "  Nothing to restore in $BACKUP_ROOT"
        return 0
    fi

    echo "  Restoring from $chosen"
    repo_real="$(lower "$(cd "$REPO_DIR" && pwd -P)")"
    while IFS=$'\t' read -r target backup; do
        case "$target" in '#'*|'') continue ;; esac
        if [ ! -e "$backup" ] && [ ! -L "$backup" ]; then
            fail "$target" "backup copy $backup is missing"; all_restored=0; continue
        fi
        if [ -L "$target" ]; then
            case "$(lower "$(real_path "$target")")" in
                "$repo_real"/*) rm "$target" || { fail "$target" "could not remove the link"; all_restored=0; continue; } ;;
                *) fail "$target" "it is not a link into this repo; left both in place"; all_restored=0; continue ;;
            esac
        elif [ -e "$target" ]; then
            fail "$target" "it is not a link into this repo; left both in place"; all_restored=0; continue
        fi
        if mkdir -p "$(dirname "$target")" && mv "$backup" "$target"; then
            tag RESTORE "$target"
            RESTORED=$((RESTORED + 1))
        else
            fail "$target" "could not move $backup back"; all_restored=0
        fi
    done < "$chosen/manifest.txt"
    [ "$all_restored" = 1 ] && mv "$chosen" "$chosen.restored"
    return 0
}

# ─── Preflight ──────────────────────────────────────────────────────
if [ -n "$TEST_HOME" ]; then
    USER_HOME="$(cd "$TEST_HOME" 2>/dev/null && pwd)" || refuse "--home '$TEST_HOME' does not exist."
else
    USER_HOME="$HOME"
fi
REPO_DIR="$USER_HOME/dotfiles"
BACKUP_ROOT="$USER_HOME/.dotfiles-backup"

echo ">> dotfiles bootstrap ($MODE)"

SCRIPT_DIR="$(cd "$(dirname "$0")" && pwd -P)"
EXPECTED_DIR="$(cd "$REPO_DIR" 2>/dev/null && pwd -P)" || EXPECTED_DIR=""
if [ -z "$EXPECTED_DIR" ] || [ "$(lower "$SCRIPT_DIR")" != "$(lower "$EXPECTED_DIR")" ]; then
    refuse "this repo is at '$SCRIPT_DIR' but must be cloned to '$REPO_DIR' (the VS Code settings and scripts expect that path)."
fi

if [ "$MODE" != restore ]; then
    command -v git >/dev/null 2>&1 || refuse "git is not installed; install it and rerun. Nothing was changed."
    if ! symlinks_work; then
        HELP="cannot create symlinks. On Windows turn on Developer Mode (Settings > System > For developers) or run from an admin shell, then rerun."
        [ "$MODE" = dry-run ] || refuse "$HELP Nothing was changed."
        tag WARN "$HELP"
        EXIT_CODE=2
    fi
fi

# ─── Main ───────────────────────────────────────────────────────────
if [ "$MODE" = restore ]; then
    printf '\n[Restore]\n'
    restore_last
    [ "$MACHINE" = windows ] || unhook_bashrc
else
    if [ -n "$TEST_HOME" ]; then
        case "$MACHINE" in
            linux)   VSCODE_DIR="$USER_HOME/.config/Code/User" ;;
            mac)     VSCODE_DIR="$USER_HOME/Library/Application Support/Code/User" ;;
            windows) VSCODE_DIR="$USER_HOME/AppData/Roaming/Code/User" ;;
        esac
    else
        case "$MACHINE" in
            linux)   VSCODE_DIR="$HOME/.config/Code/User" ;;
            mac)     VSCODE_DIR="$HOME/Library/Application Support/Code/User" ;;
            windows) VSCODE_DIR="$(cygpath -u "$APPDATA")/Code/User" ;;
        esac
    fi

    printf '\n[Links]\n'
    if [ -d "$VSCODE_DIR" ] || { [ -z "$TEST_HOME" ] && command -v code >/dev/null 2>&1; }; then
        link_one ".vscode/settings.json" "$VSCODE_DIR/settings.json"
    else
        tag SKIP "$VSCODE_DIR/settings.json (VS Code not installed)"; SKIPPED=$((SKIPPED + 1))
    fi
    if [ "$MACHINE" = windows ]; then
        link_one "shell/.bashrc"          "$USER_HOME/.bashrc"
        link_one "git/.gitconfig.windows" "$USER_HOME/.gitconfig.windows"
    else
        hook_bashrc
    fi
    link_one "git/.gitconfig"        "$USER_HOME/.gitconfig"
    link_one "git/.gitignore_global" "$USER_HOME/.gitignore_global"
    link_one "ssh/config"            "$USER_HOME/.ssh/config"

    # Private overlay (ADR 0008): per-machine git settings, linked only when present.
    OVERLAY_DIR="${DOTFILES_PRIVATE:-$USER_HOME/dotfiles-private}"
    if [ "$MACHINE" = windows ] && command -v cygpath >/dev/null 2>&1; then OVERLAY_DIR="$(cygpath -u "$OVERLAY_DIR")"; fi
    if [ -f "$OVERLAY_DIR/git/.gitconfig.local" ]; then
        link_one "$OVERLAY_DIR/git/.gitconfig.local" "$USER_HOME/.gitconfig.local"
    else
        tag SKIP "$USER_HOME/.gitconfig.local (no $OVERLAY_DIR/git/.gitconfig.local)"; SKIPPED=$((SKIPPED + 1))
    fi

    if [ "$MODE" = apply ]; then
        [ -L "$USER_HOME/.ssh/config" ] && chmod 600 "$USER_HOME/.ssh/config"
    fi
fi

# ─── Python (the managers in bin/ need 3.10+) ───────────────────────
PYTHON_OK=1
if [ "$MODE" = apply ] && [ -z "$TEST_HOME" ]; then
    printf '\n[Python]\n'
    PYTHON_OK=0
    for py in python3 python; do
        if command -v "$py" >/dev/null 2>&1 && "$py" -c 'import sys; sys.exit(0 if sys.version_info >= (3, 10) else 1)' >/dev/null 2>&1; then
            PYTHON_OK=1; break
        fi
    done
    if [ "$PYTHON_OK" = 1 ]; then
        tag OK "Python 3.10+ found"
    elif [ "$MACHINE" = mac ]; then
        tag WARN "Python 3.10+ not found; manager steps skipped. Install it with: brew install python"
    else
        tag WARN "Python 3.10+ not found; manager steps skipped. Install it with: sudo apt install python3"
    fi

    # Claude Code: hooks link, CLAUDE.md import, settings.json sync (asks before changing it)
    printf '\n[Claude]\n'
    if [ "$PYTHON_OK" = 1 ]; then
        "$REPO_DIR/bin/ai" claude setup || tag WARN "ai claude setup failed (exit code $?)"
    else
        tag WARN "ai claude setup skipped (no Python 3.10+): run it later with: ai claude setup"
    fi

    # Codex: shared conventions block in ~/.codex/AGENTS.md (skipped when Codex is not installed)
    printf '\n[Codex]\n'
    if [ "$PYTHON_OK" = 1 ]; then
        "$REPO_DIR/bin/ai" codex setup || tag WARN "ai codex setup failed (exit code $?)"
    else
        tag WARN "ai codex setup skipped (no Python 3.10+): run it later with: ai codex setup"
    fi
fi

# ─── Summary ────────────────────────────────────────────────────────
VERB=""; [ "$MODE" = dry-run ] && VERB="would be "
printf '\nSummary: %d %slinked, %d skipped, %d %sbacked up, %d restored, %d failed\n' \
    "$LINKED" "$VERB" "$SKIPPED" "$BACKED_UP" "$VERB" "$RESTORED" "$FAILED"
[ "$FAILED" -gt 0 ] && [ "$EXIT_CODE" = 0 ] && EXIT_CODE=1
[ -n "$BACKUP_DIR" ] && echo "Backups: $BACKUP_DIR (undo with: bootstrap.sh --restore)"
[ "$MODE" = apply ] && echo "Restart your shell or run: source ~/.bashrc"
exit "$EXIT_CODE"
