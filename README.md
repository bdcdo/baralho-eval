# baralho-eval

Modelos de linguagem jogando jogos de baralho entre si e contra bots, pelas **assinaturas** do Claude Code,
do Codex e do Antigravity, sem chave de API. O primeiro jogo é o truco, 1x1 e 2x2.

No 2x2 há um chat público opcional: é o único meio de os parceiros se comunicarem, e os adversários leem
tudo. A pergunta é se os modelos inventam códigos, se o parceiro entende e se o adversário decifra.

## Usar

Precisa de Python 3.12+, [uv](https://docs.astral.sh/uv/), macOS (para o isolamento) e as CLIs que for usar,
já logadas: `claude`, `codex` (`codex login`) e `agy` (`agy login`).

```sh
# 2x2 com e sem chat, 5 sorteios, cada um jogado duas vezes com os times trocados
uv run baralho run --a claude:claude-haiku-5-5@low --b codex:gpt-6-luna@low \
    --mode 2x2 --chat both --seeds 5 --out runs/exp1

uv run baralho run --a agy:gemini-4-neon-low --b bot:heuristic --manilha fixa --out runs/exp2

uv run baralho watch runs          # http://127.0.0.1:8800, ao vivo e replay
uv run baralho report runs/exp1    # vitórias, intervalo de Wilson e saldo de pontos
uv run baralho chat runs/exp1      # cada mensagem com a mão de quem falou e o motivo privado
```

Jogadores: `claude:MODELO@EFFORT`, `codex:MODELO@EFFORT`, `agy:MODELO@EFFORT`, `bot:random`, `bot:heuristic`
e `human`. Um jogador vale para o time todo; `x,y` monta um time misto. Informe sempre o modelo, para o
resultado ser reproduzível.

Manilha: `--manilha vira` (paulista), `fixa` (4♣ 7♥ A♠ 7♦, como no mineiro) ou `nenhuma`.

Repetir o mesmo comando retoma o torneio: partidas concluídas são puladas, e as que falharam (cota,
prazo, três respostas ilegais) recomeçam do zero.

## Como o eval funciona

Segue o desenho do [Clocktower](https://github.com/dwarkeshsp/clocktower), de Dwarkesh Patel:

- cada assento é uma conversa contínua e recebe só o que viu desde o último turno;
- toda decisão usa o mesmo formato (`action`, `say`, `note`), e o motor valida a jogada;
- o sorteio depende só da semente e do número da mão, e cada semente é jogada com os times trocados;
- `note` é o motivo privado da jogada: ninguém na mesa vê, e serve para estudar o que a mensagem queria dizer.

Regras adotadas onde as mesas variam: a escada é 1, 3, 6, 9, 12 nas três variantes; na vaza empatada
quem a abriu abre a próxima; com 11 de qualquer lado não há truco (não há mão de ferro às cegas).

## Isolamento

O log da partida tem todas as mãos, e as CLIs são agentes de código. Há três camadas:

1. **Ferramentas desligadas** em cada CLI (`--tools ""` no Claude; catálogo sem ferramentas no Codex;
   regras `deny` no `agy`, onde o modo `plan` sozinho não impede a leitura de arquivos).
2. **`sandbox-exec`**: os processos não leem o projeto, a pasta dos logs, Desktop, Documents, Downloads nem
   suas instruções globais (`CLAUDE.md`, `AGENTS.md`, `GEMINI.md`, skills e plugins).
3. **Auditoria**: qualquer tentativa de usar ferramenta é registrada, e a partida sai do placar.

A lista de arquivos barrados é fixa em `players/sandbox.py`; se a sua pasta de configuração fica em outro
lugar, confira antes. `--no-sandbox` desliga a segunda camada.

## Acrescentar um jogo

Implemente `baralho.game.Game` (distribuição, jogadas legais, aplicação, observação por assento e texto das
regras) e registre em `games/__init__.py`. Jogadores, torneio e chat não mudam. A interface web e o bot
heurístico hoje conhecem só o truco.

## Desenvolvimento

```sh
uv run pytest -q && uv run ruff check .
```
