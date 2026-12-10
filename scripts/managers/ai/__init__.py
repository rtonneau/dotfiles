"""Manager "ai": Claude Code, Codex and MCP wiring.

Usage:
  ai plugins install [--client all|claude|codex] [--yes] [--update] [--dry-run]
  ai plugins install <plugin@marketplace> [--client claude] [--yes] [--update] [--dry-run]
  ai plugins update <plugin_name> [--client claude] [--dry-run]
  ai mcp [list|install|update|remove] [names...] [--client all|claude|codex] [--all]
         [--env NAME=VALUE]... [--yes] [--dry-run]
  ai claude setup [--yes] [--dry-run]
  ai claude sync-settings [--check|--dry-run] [--yes [--overwrite]]
  ai claude sync-skills [--yes] [--dry-run]
  ai claude hud [--yes] [--overwrite] [--update] [--dry-run]
  ai codex setup [--dry-run]
  ai bootstrap [--yes] [--skip-plugins] [--dry-run]

ai plugins install: install the Claude Code and Codex plugins of scripts/shared/plugins.json,
then the unslop skill (ported from install-plugins, claude-install-plugins and
codex-install-plugins); with <plugin>, one Claude Code plugin. ai plugins update: update one
installed Claude Code plugin by name. See `ai plugins install --help`, `ai plugins update --help`.

ai mcp: list, install, update and remove the MCP servers of the MCP manifest
(scripts/shared/mcp-servers.json) in Claude Code and Codex, with the MCP hub (ported from
mcp-manage). See `ai mcp --help`.

ai claude: wire ~/.claude without taking it over (hooks and skills links, CLAUDE.md import,
settings.json sync, the claude-hud status line), ported from
claude-setup, claude-sync-settings, claude-sync-skills and claude-install-hud.
ai codex setup: the shared conventions block in ~/.codex/AGENTS.md (ported
from codex-setup). ai bootstrap: ai claude setup + ai plugins install --client claude on a new
machine (ported from claude-bootstrap). See `ai <group> --help`.

Exit codes: 0 ok, 1 a step failed, 2 bad usage or refused.
"""
from __future__ import annotations

import argparse
import sys

GROUPS = {
    "plugins": "install or update the Claude Code and Codex plugins and the unslop skill",
    "mcp": "list, install, update and remove the MCP servers of the MCP manifest",
    "claude": "wire ~/.claude: hooks, skills, CLAUDE.md, settings.json, HUD, project settings",
    "codex": "wire ~/.codex: the shared conventions block in AGENTS.md",
    "bootstrap": "set up Claude Code on a new machine (claude setup + plugins)",
}


def build_parser():
    parser = argparse.ArgumentParser(allow_abbrev=False, prog="ai",
                                     formatter_class=argparse.RawDescriptionHelpFormatter,
                                     description="Claude Code, Codex and MCP wiring.",
                                     epilog="Run `ai <group> --help` for a group's options.")
    sub = parser.add_subparsers(dest="group", required=True, metavar="{" + ",".join(GROUPS) + "}")
    for name, text in GROUPS.items():
        sub.add_parser(name, allow_abbrev=False, help=text)
    return parser


def main(argv):
    for stream in (sys.stdout, sys.stderr):
        if hasattr(stream, "reconfigure"):
            stream.reconfigure(encoding="utf-8", errors="replace", newline="\n")
    group = argv[0] if argv else None
    if group == "plugins":
        from . import plugins
        return plugins.main(argv[1:])
    if group == "mcp":
        from . import mcp
        return mcp.main(argv[1:])
    if group == "claude":
        from . import claude
        return claude.main(argv[1:])
    if group == "codex":
        from . import codex
        return codex.main(argv[1:])
    if group == "bootstrap":
        from . import claude
        return claude.bootstrap_main(argv[1:])
    build_parser().parse_args(argv)  # --help, or a usage error (exit 2)
    return 2
