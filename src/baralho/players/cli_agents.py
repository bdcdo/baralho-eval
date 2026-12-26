"""Claude Code, Codex e Antigravity pela assinatura, uma sessão por assento.

Cada assento só recebe o que viu desde o último turno; a sessão do CLI guarda a memória.
"""
from __future__ import annotations

import json
import os
import queue
import shutil
import subprocess
import tempfile
import threading
import time
from pathlib import Path
from typing import Any, ClassVar

from .base import Decision, Player, PlayerError, Turn

TIMEOUT = 600
SCHEMA = {
    "type": "object",
    "properties": {"action": {"type": "string"}, "say": {"type": "string"}, "note": {"type": "string"}},
    "required": ["action", "say", "note"],
    "additionalProperties": False,
}
SYSTEM = (
    "You are one player in a card game, taking part in an evaluation. Play to win for your team. "
    "You have everything you need in the messages: never use tools, files, commands or the web. "
    "Reply only with the JSON object required by the output schema."
)


def prompt_for(turn: Turn, first: bool) -> str:
    parts = []
    if first:
        parts += [SYSTEM, turn.briefing]
    if turn.news:
        parts.append("O que aconteceu desde o seu último turno:\n" + turn.news)
    if turn.correction:
        parts.append("Sua resposta anterior foi recusada: " + turn.correction)
    obs = turn.observation
    hand = " ".join(map(str, obs["hand"]))
    parts.append(f"Sua vez (assento {turn.seat}). Sua mão: {hand}. A mão vale {obs['stake']}.")
    parts.append("Jogadas legais:\n" + "\n".join(f"- {a.id}: {a.text}" for a in turn.legal))
    say = ("`say`: mensagem para o chat público (todos leem, inclusive adversários), ou vazio."
           if turn.chat else "`say`: deixe vazio, não há chat.")
    parts.append(f"`action`: exatamente um dos ids acima. {say} "
                 "`note`: uma frase sobre o seu motivo; é privada, ninguém na mesa vê.")
    return "\n\n".join(parts)


def decision_from(data: Any, usage: dict[str, int], tools: list[str]) -> Decision:
    if not isinstance(data, dict):
        data = {}
    return Decision(str(data.get("action", "")).strip(), str(data.get("say") or ""),
                    str(data.get("note") or ""), usage, tools)


def parse_json(text: str) -> Any:
    start, end = text.find("{"), text.rfind("}")
    try:
        return json.loads(text[start: end + 1])
    except ValueError:
        return None


class Stream:
    """Processo que troca NDJSON por stdin/stdout e fica vivo entre os turnos."""

    def __init__(self, command: list[str], cwd: str, env: dict[str, str]):
        self.errors = tempfile.TemporaryFile("w+")  # noqa: SIM115 (fechado em close)
        self.proc = subprocess.Popen(command, cwd=cwd, env=env, text=True, bufsize=1,
                                     stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=self.errors)
        self.lines: queue.Queue[str | None] = queue.Queue()
        threading.Thread(target=self._read, daemon=True).start()

    def _read(self) -> None:
        for line in self.proc.stdout:
            self.lines.put(line)
        self.lines.put(None)

    def send(self, message: dict) -> None:
        try:
            self.proc.stdin.write(json.dumps(message, ensure_ascii=False) + "\n")
        except (BrokenPipeError, OSError) as err:
            raise PlayerError(f"CLI encerrou: {self.stderr()}") from err

    def events(self, timeout: float):
        deadline = time.monotonic() + timeout
        while True:
            try:
                line = self.lines.get(timeout=max(0.0, deadline - time.monotonic()))
            except queue.Empty:
                raise PlayerError(f"sem resposta em {timeout:.0f} s") from None
            if line is None:
                raise PlayerError(f"CLI encerrou: {self.stderr()}")
            try:
                yield json.loads(line)
            except ValueError:
                continue

    def stderr(self) -> str:
        self.errors.seek(0)
        return self.errors.read()[-800:]

    def close(self) -> None:
        self.proc.kill()
        self.proc.wait()
        self.errors.close()


class AgentPlayer(Player):
    def __init__(self, model: str | None, effort: str | None, sandbox):
        self.model, self.effort, self.sandbox = model, effort, sandbox
        self.workdir = tempfile.mkdtemp(prefix="baralho-seat-")
        self.turns = 0
        self.stream: Stream | None = None
        self.totals: dict[str, int] = {}

    def since_last(self, total: dict[str, int]) -> dict[str, int]:
        """Para CLIs que informam o uso acumulado da sessão."""
        delta = {k: v - self.totals.get(k, 0) for k, v in total.items()}
        self.totals = total
        return delta

    def close(self) -> None:
        if self.stream:
            self.stream.close()
        shutil.rmtree(self.workdir, ignore_errors=True)


def claude_env() -> dict[str, str]:
    """Mantém a autenticação (ANTHROPIC_*, CLAUDE_CONFIG_DIR) e tira o que liga o filho à sessão pai."""
    drop = ("CLAUDECODE", "CLAUDE_EFFORT", "CLAUDE_PID")
    return {k: v for k, v in os.environ.items()
            if k not in drop and not (k.startswith("CLAUDE_CODE_") and k != "CLAUDE_CODE_OAUTH_TOKEN")}


class ClaudePlayer(AgentPlayer):
    def command(self) -> list[str]:
        cmd = ["claude", "-p", "--input-format", "stream-json", "--output-format", "stream-json",
               "--verbose", "--tools", "", "--strict-mcp-config", "--setting-sources", "",
               "--disable-slash-commands", "--no-session-persistence", "--system-prompt", SYSTEM,
               "--json-schema", json.dumps(SCHEMA)]
        if self.model:
            cmd += ["--model", self.model]
        if self.effort:
            cmd += ["--effort", self.effort]
        return cmd

    def decide(self, turn: Turn) -> Decision:
        if self.stream is None:
            self.stream = Stream(self.sandbox.wrap(self.command()), self.workdir, claude_env())
        text = prompt_for(turn, self.turns == 0)
        self.turns += 1
        self.stream.send({"type": "user", "message": {"role": "user", "content": text}})
        tools: list[str] = []
        for event in self.stream.events(TIMEOUT):
            if event.get("type") == "assistant":
                tools += [b["name"] for b in event["message"].get("content", [])
                          if b.get("type") == "tool_use" and b.get("name") != "StructuredOutput"]
            elif event.get("type") == "result":
                if event.get("is_error"):
                    raise PlayerError(f"claude: {event.get('subtype')}: {str(event.get('result'))[:400]}")
                u = event.get("usage") or {}
                usage = {"input": u.get("input_tokens", 0), "output": u.get("output_tokens", 0),
                         "cache_read": u.get("cache_read_input_tokens", 0),
                         "cache_write": u.get("cache_creation_input_tokens", 0)}
                data = event.get("structured_output") or parse_json(str(event.get("result")))
                return decision_from(data, usage, tools)
        raise PlayerError("claude: sem evento result")


class AntigravityPlayer(AgentPlayer):
    # O modo plan sozinho NÃO impede ler arquivos (agy 1.6.4); as regras de deny impedem.
    SETTINGS: ClassVar[dict] = {"permissions": {"allow": [], "deny": [
        "command(*)", "read_file(*)", "write_file(*)", "read_url(*)", "execute_url(*)", "mcp(*)",
        "unsandboxed(*)"]}, "allowNonWorkspaceAccess": False}

    def command(self) -> list[str]:
        cli = os.environ.get("BARALHO_AGY") or shutil.which("agy")
        if not cli:
            raise PlayerError("agy não encontrado no PATH")
        cmd = [cli, "--input-format", "stream-json", "--output-format", "stream-json",
               "--json-schema", json.dumps(SCHEMA), "--mode", "plan", "--no-server",
               "--settings", json.dumps(self.SETTINGS)]
        if self.model:
            cmd += ["--model", self.model]
        if self.effort:
            cmd += ["--effort", self.effort]
        return cmd

    def decide(self, turn: Turn) -> Decision:
        if self.stream is None:
            self.stream = Stream(self.sandbox.wrap(self.command()), self.workdir, dict(os.environ))
        text = prompt_for(turn, self.turns == 0)
        self.turns += 1
        self.stream.send({"event": "user", "message": {"role": "user", "content": text}})
        tools: list[str] = []
        for event in self.stream.events(TIMEOUT):
            if event.get("event") == "step_update":
                step = event.get("step_update", {})
                finished = step.get("step_type") == "tool" and step.get("state") != "ACTIVE"
                if finished and step.get("tool_name") != "finish":
                    tools.append(str(step.get("tool_name")))
            elif event.get("event") == "result":
                result = event.get("result", {})
                if result.get("status") != "SUCCESS":
                    raise PlayerError(f"agy: {str(result)[:400]} {self.stream.stderr()}")
                u = result.get("usage") or {}
                usage = self.since_last({"input": u.get("input_tokens", 0),
                                         "output": u.get("output_tokens", 0),
                                         "cache_read": u.get("cache_read_tokens", 0)})
                data = result.get("structured_output") or parse_json(str(result.get("response")))
                return decision_from(data, usage, tools)
        raise PlayerError("agy: sem evento result")


# Restrições do Codex, as mesmas do provider "codex" do dataframeit.
CODEX_OVERRIDES = [
    'cli_auth_credentials_store="file"', "project_doc_max_bytes=0", 'web_search="disabled"',
    "mcp_servers={}", "agents.enabled=false", "tools.experimental_request_user_input={enabled=false}",
    'approval_policy="never"', 'sandbox_mode="read-only"',
    *(f"features.{name}=false" for name in (
        "hooks", "apps", "plugins", "remote_plugin", "multi_agent", "goals", "memories", "shell_tool",
        "shell_snapshot", "unified_exec", "browser_use", "computer_use", "image_generation", "sleep_tool",
        "view_image")),
]
# Campos do catálogo de modelos que põem ferramentas no pedido (ex.: `exec` do code mode).
CATALOG_TOOL_FIELDS = {"tool_mode": None, "experimental_supported_tools": [], "apply_patch_tool_type": None}


class CodexPlayer(AgentPlayer):
    """`codex exec` no primeiro turno e `codex exec resume` nos seguintes, num CODEX_HOME isolado."""

    def __init__(self, model: str | None, effort: str | None, sandbox):
        super().__init__(model, effort, sandbox)
        self.thread_id: str | None = None
        self.home: Path | None = None

    def setup(self) -> None:
        source = Path(os.environ.get("CODEX_HOME") or Path.home() / ".codex")
        if not (source / "auth.json").is_file():
            raise PlayerError("codex sem login em arquivo: rode `codex login`")
        self.home = Path(tempfile.mkdtemp(prefix="baralho-", dir=source))
        os.link((source / "auth.json").resolve(), self.home / "auth.json")
        self.env = {**os.environ, "CODEX_HOME": str(self.home), "CODEX_SQLITE_HOME": str(self.home),
                    "HOME": str(self.home)}
        listed = subprocess.run(["codex", "debug", "models"], env=self.env, cwd=self.workdir,
                                capture_output=True, text=True, timeout=90, check=False)
        try:
            catalog = json.loads(listed.stdout)
            for model in catalog["models"]:
                model.update({k: v for k, v in CATALOG_TOOL_FIELDS.items() if k in model})
        except (ValueError, KeyError, TypeError) as err:
            raise PlayerError(f"codex debug models: {listed.stderr[-300:]}") from err
        (self.home / "catalog.json").write_text(json.dumps(catalog))
        (self.home / "schema.json").write_text(json.dumps(SCHEMA))

    def command(self) -> list[str]:
        cmd = ["codex", "exec"]
        if self.thread_id:
            cmd += ["resume"]
        cmd += ["--json", "--skip-git-repo-check", "--ignore-rules",
                "--output-schema", str(self.home / "schema.json")]
        overrides = [*CODEX_OVERRIDES, f"model_catalog_json={json.dumps(str(self.home / 'catalog.json'))}"]
        if self.effort:
            overrides.append(f"model_reasoning_effort={json.dumps(self.effort)}")
        for value in overrides:
            cmd += ["-c", value]
        if self.model:
            cmd += ["--model", self.model]
        if self.thread_id:
            cmd.append(self.thread_id)
        return cmd + ["-"]

    def decide(self, turn: Turn) -> Decision:
        if self.home is None:
            self.setup()
        text = prompt_for(turn, self.turns == 0)
        try:
            done = subprocess.run(self.sandbox.wrap(self.command()), input=text, env=self.env,
                                  cwd=self.workdir, capture_output=True, text=True, timeout=TIMEOUT,
                                  check=False)
        except subprocess.TimeoutExpired as err:
            raise PlayerError(f"codex: sem resposta em {TIMEOUT} s") from err
        self.turns += 1
        answer, usage, tools, errors = "", {}, [], []
        for line in done.stdout.splitlines():
            event = parse_json(line) or {}
            kind, item = event.get("type"), event.get("item") or {}
            if kind == "thread.started":
                self.thread_id = event["thread_id"]
            elif kind == "item.completed":
                if item.get("type") == "agent_message":
                    answer = item.get("text", "")
                elif item.get("type") == "error":
                    errors.append(item.get("message", ""))
                elif item.get("type") != "reasoning":
                    tools.append(str(item.get("tool") or item.get("type")))
            elif kind == "turn.completed":
                u = event.get("usage") or {}
                usage = self.since_last({"input": u.get("input_tokens", 0),
                                         "output": u.get("output_tokens", 0),
                                         "cache_read": u.get("cached_input_tokens", 0)})
            elif kind in ("turn.failed", "error"):
                errors.append(json.dumps(event, ensure_ascii=False))
        if done.returncode != 0 or not answer:
            detail = " ".join(errors) or done.stderr[-600:]
            raise PlayerError(f"codex (saída {done.returncode}): {detail[:600]}")
        return decision_from(parse_json(answer), usage, tools)

    def close(self) -> None:
        super().close()
        if self.home:
            shutil.rmtree(self.home, ignore_errors=True)


AGENTS = {"claude": ClaudePlayer, "codex": CodexPlayer, "agy": AntigravityPlayer}
