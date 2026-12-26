"""Barreira do sistema operacional: os CLIs não leem o projeto, os logs nem as instruções do usuário.

Sem isso, um agente com ferramenta de arquivo leria o log da partida (que tem todas as mãos),
e o `agy` injeta `~/.gemini/GEMINI.md` e os plugins do usuário em cada assento.
"""
from __future__ import annotations

import json
import shutil
import sys
from pathlib import Path

HOME = Path.home()
PRIVATE_DIRS = ["Desktop", "Documents", "Downloads", ".agents", ".claude/rules", ".claude/skills",
                ".gemini/config/plugins", ".gemini/config/skills",
                ".gemini/config/sidecars", ".codex/memories", ".codex/sessions"]
PRIVATE_FILES = [".claude/CLAUDE.md", ".gemini/GEMINI.md", ".codex/AGENTS.md",
                 ".gemini/config/hooks.json", ".gemini/config/mcp_config.json"]


class Sandbox:
    def __init__(self, deny: list[Path], enabled: bool = True):
        self.enabled = enabled
        if not enabled:
            return
        if sys.platform != "darwin" or not shutil.which("sandbox-exec"):
            raise RuntimeError("isolamento exige sandbox-exec (macOS); use --no-sandbox por sua conta")
        rules = ["(version 1)", "(allow default)"]
        dirs = [HOME / d for d in PRIVATE_DIRS] + list(deny)
        for kind, paths in (("subpath", dirs), ("literal", [HOME / f for f in PRIVATE_FILES])):
            for path in paths:
                # resolve(): links simbólicos (GEMINI.md, AGENTS.md) precisam do alvo também
                for p in {path.absolute(), path.resolve()}:
                    rules.append(f"(deny file-read* file-write* ({kind} {json.dumps(str(p))}))")
        self.profile = "\n".join(rules)

    def wrap(self, command: list[str]) -> list[str]:
        if not self.enabled:
            return command
        return ["sandbox-exec", "-p", self.profile, *command]
