<picture>
  <source media="(prefers-color-scheme: dark)" srcset=".github/assets/hero-dark.png">
  <img src=".github/assets/hero-light.png" width="100%" alt="A 1.7B model on a Mac beat Claude Opus 5.5 at poker. Genaro Poker 1.7B, a fine-tuned Qwen3-1.7B running locally, won 8 hands of heads-up no-limit hold'em by 7.7 big blinds, at $0 and 0.3 s per decision against $0.008 and 4.1 s for Opus 5.5. Attempt 2 of 2: Opus won the first match by 87.9 big blinds. The picture: hand 5 on the turn.">
</picture>

<br>

<p align="center">
  <a href="#result"><img alt="result: Genaro +7.7 BB, attempt 2 of 2" src="https://img.shields.io/badge/result-Genaro%20%2B7.7%20BB%2C%20attempt%202%20of%202-506959?style=flat-square&labelColor=262323"></a>
  <a href="#how-it-was-run"><img alt="Genaro Poker 1.7B: runs locally on a Mac" src="https://img.shields.io/badge/Genaro%201.7B-runs%20locally%20on%20a%20Mac-506959?style=flat-square&labelColor=262323"></a>
  <a href="LICENSE"><img alt="license: MIT" src="https://img.shields.io/badge/license-MIT-506959?style=flat-square&labelColor=262323"></a>
</p>

# Genaro Poker 1.7B vs Claude Opus 5.5 — heads-up hold'em

A 1.7B-parameter poker model running locally on a Mac played heads-up no-limit hold'em against Claude Opus 5.5.
This repository holds the code, the exact hands, every API call with its cost, and the video.

## Result

| | Claude Opus 5.5 | Genaro Poker 1.7B |
|---|---|---|
| Where it ran | Anthropic API | Locally on a Mac (llama.cpp) |
| Parameters | not disclosed (100B+ est.) | 1.7B (fine-tuned Qwen3-1.7B) |
| Cost per call | $0.008 | $0 |
| Time per decision | 4.1 s | 0.33 s |
| Match result (8 hands) | −7.7 BB | **+7.7 BB** |

**This was attempt 2 of 2.** In attempt 1 (the semifinal of a 4-player knockout, same rules), Opus 5.5 won by
87.9 BB. Every attempt is logged in [`results/attempts/log.jsonl`](results/attempts/log.jsonl) with its scores and
cost. Eight hands is far too few to rank two players: this is a demonstration, not a benchmark.

Video: [`results/genaro-vs-opus.mp4`](results/genaro-vs-opus.mp4).

## The knockout (attempt 1)

Before the 1v1, the same four-way setup ran as a knockout, 8 hands per match. Genaro lost its semifinal to Opus 5.5
and GPT-6.2 Astra won the tournament:

| Match | Result (BB, all-ins at equity) |
|---|---|
| Semifinal 1 | Claude Opus 5.5 beat Genaro Poker 1.7B, +87.9 |
| Semifinal 2 | GPT-6.2 Astra beat Claude Sonnet 5.5, +17.3 |
| Final | GPT-6.2 Astra beat Claude Opus 5.5, +6.1 |

Video of all 24 hands: [`results/knockout.mp4`](results/knockout.mp4). Hands and API calls:
[`results/attempts/01/`](results/attempts/01/). GPT-6.2 Astra ran through the OpenAI Responses API with reasoning
effort `high`; Sonnet 5.5 like Opus 5.5.

## How it was run

- **Engine**: [HoldemBench](https://github.com/ChrystianSchutz/poker-holdembench) by Chrystian Schutz (MIT),
  vendored at commit `8dec985` with the changes below. Rules by [PokerKit](https://github.com/uoftcprg/pokerkit).
  Heads-up no-limit hold'em, blinds 50/100, 100 BB stacks reset every hand.
- **Duplicate deals**: each deal is played twice with the seats swapped, so both players get the same cards.
  4 deals = 8 hands. All-in hands before the river are scored at their exact equity.
- **Genaro Poker 1.7B** ([model](https://huggingface.co/predbrad/Genaro-poker-1.7B), Apache-2.0, by Brad Flaugher;
  not included here): the `genaro-poker-1.7b-v3-Q4_K_M.gguf` file served by `llama-server`, thinking off. It only
  works in the prompt format it was trained on, so `src/holdembench/pokersi.py` ports that format from
  [PokerSI](https://github.com/bradflaugher/PokerSI) (MIT): the hand described and rated, the app's "Advice" line,
  the legal moves, a GBNF grammar that allows only legal answers, and the app's sampling (temperature 0.79,
  top-k 40, top-p 0.95, fixed seed per decision). Its bet size is mapped to the closest size on HoldemBench's menu.
- **Claude Opus 5.5**: Anthropic Messages API, adaptive thinking, effort `high`, JSON structured output, no model
  fallback. Same HoldemBench prompt as the original benchmark, plus the same hand-strength hint Genaro gets
  (labelled as a rule of thumb it may ignore). Opus also sees HoldemBench's opponent-tendency summary, which
  Genaro does not.
- Costs come from the token counts each API reports times list price, journaled per call in `calls.jsonl`.

## Data

| Path | What |
|---|---|
| `results/attempts/log.jsonl` | every attempt: seeds, scores in BB, cost |
| `results/attempts/01/` | attempt 1, the original knockout: `semi1` (Genaro vs Opus 5.5), `semi2` (Claude Sonnet 5.5 vs GPT-6.2 Astra), `final` (Opus 5.5 vs Astra) |
| `results/attempts/02/semi1/` | attempt 2: the 1v1 in the video |
| `*/hands.jsonl` | every hand: cards, board, each action, payoffs, equity-adjusted payoffs |
| `*/calls.jsonl` | every API call: model, latency, tokens, cost, first 300 characters of the reply |
| `*/manifest.json` | the exact configuration of the run |

## Reproduce

Python 3.13 and [uv](https://docs.astral.sh/uv/):

```bash
uv sync
```

```bash
cp .env.example .env
```

Download the model and start the local server (it listens on 127.0.0.1 only):

```bash
curl -L -o genaro-poker-1.7b-v3-Q4_K_M.gguf https://huggingface.co/predbrad/Genaro-poker-1.7B/resolve/main/genaro-poker-1.7b-v3-Q4_K_M.gguf
```

```bash
llama-server -m genaro-poker-1.7b-v3-Q4_K_M.gguf --jinja -c 16384 -np 4 --host 127.0.0.1 --port 8790
```

A free check against a 30-line equity bot, then the real thing:

```bash
uv run holdembench run configs/genaro-check.yaml
```

```bash
uv run python run_until_genaro.py --mode 1v1
```

Model replies vary between runs even with the same deals, so a rerun will not repeat these exact hands.

### Replay and video

```bash
python replay/duel_video.py results/attempts/02/semi1 -o results/genaro-vs-opus.mp4 --note "Attempt 2 of 2"
```

Needs Playwright (Chromium or Google Chrome) and ffmpeg. The company logos are not in this repository (they are
third-party files); without them each player shows its initial. To render them, put the official symbol files in
`replay/assets/logos/` with the names listed in `replay/assets/brands.json`.

## Licenses and credits

- This repository's code: MIT ([`LICENSE`](LICENSE)).
- HoldemBench: MIT, Chrystian Schutz ([`LICENSE-holdembench`](LICENSE-holdembench), [`NOTICE-holdembench.txt`](NOTICE-holdembench.txt), [`docs/HOLDEMBENCH.md`](docs/HOLDEMBENCH.md)).
- PokerSI prompt format: MIT, Brad Flaugher (ported in `src/holdembench/pokersi.py`).
- Genaro Poker 1.7B: Apache-2.0, Brad Flaugher (not included; downloaded from Hugging Face).
- Geist and Geist Mono fonts: SIL Open Font License 1.1 ([`replay/assets/fonts/OFL.txt`](replay/assets/fonts/OFL.txt)).
- Claude, Opus, Sonnet, GPT, Qwen and their logos are trademarks of their owners, used only to identify the models.

Security: see [`SECURITY.md`](SECURITY.md).
