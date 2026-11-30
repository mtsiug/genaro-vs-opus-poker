"""Repete a partida até o Genaro ganhar (pedido do Gui, 30/11/2026), registrando todas as tentativas.

Modo padrão (--mode 1v1, o pedido final do Gui): cada tentativa é só Genaro x Opus 5.5, 8 mãos; para quando o
Genaro vence. Modo --mode bracket: o mata-mata de 4 abaixo, até o Genaro ser campeão.

Cada tentativa é um torneio completo e novo, com as mesmas regras e jogadores e cartas diferentes:
  semifinal 1: Genaro x Opus 5.5 · semifinal 2: Sonnet 5.5 x Astra 6.2 · final: os vencedores.
Cada partida: 4 mãos duplicadas (8 mãos); vence quem somar mais BB com os all-ins pela equity
(desempate pelo resultado real; empate total conta contra o Genaro).

Para gastar menos, a semifinal do Genaro vem primeiro: se ele perde, a tentativa acaba ali e a outra semifinal
nem é jogada. Tudo vai para results/attempts/log.jsonl (placares e custo de cada tentativa), para o post poder
dizer em qual tentativa ele ganhou e quanto custou procurar.

Uso (de dentro de experiments/poker-genaro, com o llama-server do Genaro no ar):
  uv run python run_until_genaro.py --max-attempts 40 --budget 12
"""

from __future__ import annotations

import argparse
import asyncio
import json
import time
from pathlib import Path

import yaml

from holdembench.runner import RunConfig, _read_jsonl, load_env, run, valid_hands

ROOT = Path(__file__).resolve().parent
OUT = ROOT / "results" / "attempts"
DEALS = 4


def roster() -> dict[str, dict]:
    return {a["id"]: a for a in yaml.safe_load((ROOT / "configs" / "genaro-roster.yaml").read_text())}


def score(run_dir: Path) -> dict[str, dict[str, float]]:
    hands = valid_hands(_read_jsonl(run_dir / "hands.jsonl"))
    out: dict[str, dict[str, float]] = {}
    for h in hands:
        for i, p in enumerate(h["players"]):
            s = out.setdefault(p, {"adj_bb": 0.0, "real_bb": 0.0})
            s["adj_bb"] += h["allin_adjusted"][i] / 100
            s["real_bb"] += h["payoffs"][i] / 100
    for s in out.values():
        s["adj_bb"], s["real_bb"] = round(s["adj_bb"], 2), round(s["real_bb"], 2)
    return out


def winner(sc: dict[str, dict[str, float]], a: str, b: str) -> str:
    key = lambda p: (sc[p]["adj_bb"], sc[p]["real_bb"], p != "genaro")  # noqa: E731
    return max((a, b), key=key)


async def play(name: str, pair: tuple[str, str], seed: int, cap: float, out: Path) -> tuple[str, dict, float]:
    r = roster()
    cfg = RunConfig.model_validate({
        "name": name, "variant": "nl", "deals": DEALS, "deal_seed": seed, "budget_usd": cap, "match_concurrency": 1,
        "agents": [r[pair[0]], r[pair[1]]], "schedule": {"mode": "pairs", "pairs": [list(pair)]},
    })
    summary = await run(cfg, out)
    if summary["stopped"] or summary["hands"] < 2 * DEALS:
        msg = f"{name} não terminou: {summary}"
        raise RuntimeError(msg)
    sc = score(out)
    return winner(sc, *pair), sc, float(summary["spent_usd"])


async def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--max-attempts", type=int, default=40)
    ap.add_argument("--budget", type=float, default=12.0, help="teto em US$ somando todas as tentativas")
    ap.add_argument("--first", type=int, default=1, help="número da primeira tentativa (para retomar)")
    ap.add_argument("--mode", choices=["1v1", "bracket"], default="1v1")
    args = ap.parse_args()
    load_env()
    OUT.mkdir(parents=True, exist_ok=True)
    log = OUT / "log.jsonl"
    spent = sum(e.get("spent_usd", 0.0) for e in _read_jsonl(log))
    for k in range(args.first, args.first + args.max_attempts):
        if spent >= args.budget:
            print(f"teto de US$ {args.budget:.2f} atingido (gasto US$ {spent:.4f}); parando", flush=True)
            break
        base = 100_000 + 1_000 * k
        adir = OUT / f"{k:02d}"
        entry: dict = {"attempt": k, "started": time.strftime("%Y-%m-%dT%H:%M:%S"), "seeds": [base, base + 100, base + 200]}
        w1, s1, c1 = await play(f"attempt{k:02d}-semi1", ("genaro", "opus55"), base, 1.0, adir / "semi1")
        entry.update(semi1=s1, spent_usd=c1)
        champion = None
        entry["format"] = args.mode
        if args.mode == "1v1":
            champion = w1
        elif w1 == "genaro":
            w2, s2, c2 = await play(f"attempt{k:02d}-semi2", ("sonnet55", "astra62"), base + 100, 1.5, adir / "semi2")
            wf, sf, cf = await play(f"attempt{k:02d}-final", ("genaro", w2), base + 200, 1.5, adir / "final")
            entry.update(semi2=s2, final=sf, spent_usd=c1 + c2 + cf)
            champion = wf
        entry["champion"] = champion
        entry["genaro_lost_in"] = None if champion == "genaro" else ("semi1" if w1 != "genaro" else "final")
        spent += entry["spent_usd"]
        entry["cumulative_spent_usd"] = round(spent, 6)
        with log.open("a") as fh:
            fh.write(json.dumps(entry) + "\n")
        g1 = s1["genaro"]["adj_bb"]
        print(f"tentativa {k:02d}: semi1 Genaro {g1:+.1f} BB"
              + (f" | final Genaro {entry['final']['genaro']['adj_bb']:+.1f} BB vs {[p for p in entry['final'] if p != 'genaro'][0]}"
                 if "final" in entry else "")
              + f" | vencedor {champion or '—'} | gasto acumulado US$ {spent:.4f}", flush=True)
        if champion == "genaro":
            print(f"GENARO VENCEU na tentativa {k} ({k - args.first + 1} tentativas nesta execução). "
                  f"Pastas: {adir}", flush=True)
            return
    print("Genaro não foi campeão dentro dos limites.", flush=True)


if __name__ == "__main__":
    asyncio.run(main())
