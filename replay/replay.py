"""Gera o replay (HTML autocontido) de um confronto heads-up do torneio de pôquer.

Mesma família do replay de xadrez (experiments/xadrez-sonnet-vs-lfm/replay.py): DS da Nest (o do site,
design/hero/benchmarks/bench.css), modo claro e escuro, fontes Geist e Geist Mono embutidas, os dados dentro do
HTML. Uma tela só, em inglês: a barra de cada modelo (nome, parâmetros, custo e latência da chamada), a mesa com as
cartas dos dois abertas (como na TV), o board, o pote, as fichas apostadas na frente de cada um, o botão do dealer
e o rótulo de cada ação. O placar é a soma do allin_adjusted (em BB) até a mão mostrada.

Cada passo é uma ação; cada rua ganha um passo para as cartas do board e cada mão um passo final (showdown ou
fold, com o pote indo para quem ganhou). Os passos já saem prontos daqui (estado completo da mesa); o JS só desenha.

replay.html?video abre o modo de vídeo (sem a marca e sem os controles, sempre claro); video.py grava o MP4 com os
ganchos window.__step(i) e window.__seek(ms).

Uso:
  python replay/replay.py <run_dir> [--match a__vs__b] [--hands 0,1,5] [--out arquivo.html]
"""

from __future__ import annotations

import argparse
import base64
import itertools
import json
from collections import Counter
from pathlib import Path

HERE = Path(__file__).resolve().parent
FONTS = HERE / "assets" / "fonts"          # Geist e Geist Mono (SIL OFL 1.1, ver assets/fonts/OFL.txt)
LOGOS = HERE / "assets" / "logos"          # símbolos oficiais das empresas, só para identificar cada modelo
BRANDS = HERE / "assets" / "brands.json"  # qual arquivo em cada tema e o zoom de cada marca, como no site
PLAYERS = HERE / "players.json"

RANKS = "23456789TJQKA"
NAME = {2: "Two", 3: "Three", 4: "Four", 5: "Five", 6: "Six", 7: "Seven", 8: "Eight", 9: "Nine", 10: "Ten",
        11: "Jack", 12: "Queen", 13: "King", 14: "Ace"}


def font_faces() -> str:
    faces = []
    for family, name in (("Geist", "geist-latin.woff2"), ("Geist Mono", "geist-mono-latin.woff2")):
        f = FONTS / name
        if not f.exists():
            continue
        b64 = base64.b64encode(f.read_bytes()).decode()
        faces.append(f"@font-face{{font-family:'{family}';src:url(data:font/woff2;base64,{b64}) format('woff2');"
                     f"font-weight:100 900;font-display:block}}")
    if len(faces) < 2:  # fora do repo: as mesmas fontes pelo Google Fonts
        return "@import url('https://fonts.googleapis.com/css2?family=Geist:wght@300..600&family=Geist+Mono:wght@400..500&display=swap');"
    return "\n".join(faces)


def _uri(f: Path) -> str:
    mime = "image/svg+xml" if f.suffix == ".svg" else "image/png"
    return f"url(data:{mime};base64,{base64.b64encode(f.read_bytes()).decode()})"


def logo_css(domains) -> str:
    """O chip de marca do site (bench.css, "the brand logos"): o arquivo de cada tema vai embutido uma vez, em
    variáveis da classe da marca; o tema escuro troca --lg-l por --lg-d."""
    try:
        per = json.loads(BRANDS.read_text())["perDomain"]
    except (OSError, KeyError, ValueError):
        per = {}
    rules = []
    for dom in sorted({d for d in domains if d}):
        L = (per.get(dom) or {}).get("local")
        if not L or not (LOGOS / L["light"]).exists():
            continue
        parts = [f"--lg-l:{_uri(LOGOS / L['light'])}"]
        if L.get("dark") and L["dark"] != L["light"] and (LOGOS / L["dark"]).exists():
            parts.append(f"--lg-d:{_uri(LOGOS / L['dark'])}")
        if L.get("zoom"):
            parts.append(f"--z:{L['zoom']}")
        rules.append(f".b-{dom.replace('.', '-')}{{{';'.join(parts)}}}")
    return "\n".join(rules)


# ===== avaliação de mãos (7 cartas): só para o showdown e a equity da sequência depois do all-in =====

def _rv(c: str) -> int:
    return RANKS.index(c[0]) + 2


def score5(cs) -> tuple:
    rs = sorted((_rv(c) for c in cs), reverse=True)
    flush = len({c[1] for c in cs}) == 1
    groups = sorted(Counter(rs).items(), key=lambda g: (g[1], g[0]), reverse=True)
    shape, tops = [g[1] for g in groups], [g[0] for g in groups]
    hi = None
    if len(groups) == 5:
        if rs[0] - rs[4] == 4:
            hi = rs[0]
        elif rs == [14, 5, 4, 3, 2]:
            hi = 5
    if hi and flush:
        return (8, hi)
    if shape[0] == 4:
        return (7, *tops)
    if shape[:2] == [3, 2]:
        return (6, *tops)
    if flush:
        return (5, *rs)
    if hi:
        return (4, hi)
    if shape[0] == 3:
        return (3, *tops)
    if shape[:2] == [2, 2]:
        return (2, *tops)
    if shape[0] == 2:
        return (1, *tops)
    return (0, *rs)


def best5(cards: list[str]) -> tuple[tuple, tuple]:
    return max(((score5(c), c) for c in itertools.combinations(cards, 5)), key=lambda x: x[0])


def _pl(r: int) -> str:
    return "Sixes" if r == 6 else NAME[r] + "s"


def hand_name(sc: tuple) -> tuple[str, str]:
    """(categoria, detalhe), p. ex. ("Two pair", "Kings and Nines")."""
    k, t = sc[0], sc[1:]
    if k == 8:
        return ("Royal flush", "") if t[0] == 14 else ("Straight flush", f"{NAME[t[0]]} high")
    if k == 7:
        return "Four of a kind", _pl(t[0])
    if k == 6:
        return "Full house", f"{_pl(t[0])} full of {_pl(t[1])}"
    if k == 5:
        return "Flush", f"{NAME[t[0]]} high"
    if k == 4:
        return "Straight", f"{NAME[t[0]]} high"
    if k == 3:
        return "Three of a kind", _pl(t[0])
    if k == 2:
        return "Two pair", f"{_pl(t[0])} and {_pl(t[1])}"
    if k == 1:
        return "Pair", _pl(t[0])
    return "High card", NAME[t[0]]


def equity(h0: list[str], h1: list[str], board: list[str]) -> list[float]:
    """Equity exata do pk 0 e do pk 1 com o board conhecido (só a partir do flop: até 990 sequências)."""
    used = set(h0 + h1 + board)
    deck = [r + s for r in RANKS for s in "shdc" if r + s not in used]
    w = [0.0, 0.0]
    n = 0
    for extra in itertools.combinations(deck, 5 - len(board)):
        b = board + list(extra)
        a, c = best5(h0 + b)[0], best5(h1 + b)[0]
        if a > c:
            w[0] += 1
        elif c > a:
            w[1] += 1
        else:
            w[0] += .5
            w[1] += .5
        n += 1
    return [w[0] / n, w[1] / n]


# ===== leitura do run =====

def load_hands(run_dir: Path) -> list[dict]:
    """A última versão de cada mão; as anuladas por falha do provedor ficam de fora (como no runner)."""
    latest: dict[tuple[str, int], dict] = {}
    for line in (run_dir / "hands.jsonl").read_text().splitlines():
        if not line.strip():
            continue
        try:
            h = json.loads(line)
        except json.JSONDecodeError:
            continue  # linha cortada de um run interrompido
        latest[(h["match_id"], h["hand_index"])] = h

    def void(h):
        for a in h["actions"]:
            err = str(a.get("m_error") or "")
            if a.get("m_provider_error") or err.startswith(("HTTP ", "non-JSON")) or "Error:" in err or "Timeout" in err:
                return True
        return False

    return [h for h in latest.values() if not void(h)]


def player_meta(pid: str, manifest: dict, table: dict) -> dict:
    agents = {a["id"]: a for a in manifest.get("config", {}).get("agents", [])}
    a = agents.get(pid, {})
    m = dict(table.get(pid) or {})
    m.setdefault("name", pid)
    m.setdefault("params", "")
    m["id"] = pid
    m["small"] = bool(m.get("small"))
    m["bot"] = a.get("tier") == "bot" or (not a and pid in ("rock", "equity_tag", "random", "maniac", "calling_station"))
    return m


def fbb(chips: float, bb: int) -> str:
    v = round(chips / bb, 2)
    s = f"{v:.2f}".rstrip("0").rstrip(".")
    return f"{s} BB"


# ===== os passos de uma mão =====

def hand_steps(h: dict, hi: int, pos_of_id: dict, score_before: list[float], bb_size: int) -> tuple[dict, list[dict]]:
    pk_pos = [pos_of_id[h["players"][0]], pos_of_id[h["players"][1]]]   # pk 0 = BB, pk 1 = SB (botão)
    pos_pk = [pk_pos.index(0), pk_pos.index(1)]
    acts = h["actions"]
    first = next((a for a in acts if a["street"] == "preflop"), None)
    if first:
        start = first["stack_before"] + first["my_bet"]
        blinds = [first["opp_bet"], first["my_bet"]] if first["seat"] == "SB" else [first["my_bet"], first["opp_bet"]]
    else:
        start, blinds = 100 * bb_size, [bb_size, bb_size // 2]
    board = list(h["board"])
    holes = h["holes"]

    com = list(blinds)            # fichas postas na mão, por pk
    bets = list(blinds)           # na frente de cada um nesta rua
    pot = 0                       # recolhido ao centro
    nb = 0
    folded = [False, False]
    pills = [None, None]
    last_call = [None, None]
    eq = None
    steps: list[dict] = []
    allin = h.get("allin")

    def by_pos(arr):
        return [arr[pos_pk[0]], arr[pos_pk[1]]]

    def snap(kind, **extra):
        s = {"h": hi, "k": kind, "st": by_pos([start - com[0], start - com[1]]), "bt": by_pos(bets), "pot": pot,
             "nb": nb, "fd": by_pos(folded), "pl": by_pos(pills), "cl": by_pos(last_call), "eq": eq,
             "sc": [round(x, 2) for x in score_before]}
        s.update(extra)
        steps.append(s)

    def deal_street(next_nb, runout=False):
        nonlocal pot, nb, pills, eq
        swept = by_pos(bets)
        pot += bets[0] + bets[1]
        bets[0] = bets[1] = 0
        prev_nb, nb = nb, next_nb
        pills = [None, None]
        if runout and allin is not None and nb < 5:
            if nb == allin["board_len"]:
                e = allin["equity"]
            else:
                e = equity(holes[0], holes[1], board[:nb])
            eq = by_pos([round(e[0] * 100), round(e[1] * 100)])
        else:
            eq = None
        snap("street", sw=swept, nb0=prev_nb)

    snap("deal")
    for j, a in enumerate(acts):
        if a["board_len"] > nb:
            deal_street(a["board_len"])
        i = 0 if a["seat"] == "BB" else 1
        kind = a["kind"]
        stack = a["stack_before"]
        my = bets[i]
        if kind in ("bet", "raise") and a.get("to") is not None:
            new = a["to"]
        elif kind == "all_in":
            new = a["to"] if a.get("to") is not None else my + stack
        elif kind == "call":
            new = my + min(a["to_call"], stack)
        else:
            new = my
        add = new - my
        com[i] += add
        bets[i] = new
        allin_now = start - com[i] == 0 and kind not in ("fold", "check")
        if kind == "fold":
            folded[i] = True
            p = {"t": "Fold", "c": "f"}
        elif kind == "check":
            p = {"t": "Check"}
        elif kind == "call":
            p = {"t": "Call", "a": fbb(add, bb_size)}
        elif kind == "bet":
            p = {"t": "Bet", "a": fbb(new, bb_size)}
        elif kind == "raise":
            p = {"t": "Raise to", "a": fbb(new, bb_size)}
        else:
            p = {"t": "All-in", "a": fbb(new, bb_size)}
        if allin_now:
            p["c"] = "x"
            if kind != "all_in":
                p["d"] = "All-in"
        if a.get("fallback"):
            p["d"] = "invalid answer"
        pills[i] = p
        last_call[i] = {"c": a.get("m_cost"), "l": a.get("m_latency_s")}
        # a equity aparece quando os dois ficam all-in antes do river (o número do próprio benchmark)
        if allin is not None and j == len(acts) - 1 and nb == allin["board_len"]:
            eq = by_pos([round(allin["equity"][0] * 100), round(allin["equity"][1] * 100)])
        snap("act", now=pk_pos[i])

    # a sequência do board depois de um all-in
    while nb < len(board):
        deal_street(3 if nb == 0 else nb + 1, runout=True)

    # o pote vai para quem ganhou
    pay = h["payoffs"]
    adj = h["allin_adjusted"]
    swept = by_pos(bets)
    final = [start + pay[0], start + pay[1]]
    if pay[0] > 0:
        win = pk_pos[0]
    elif pay[1] > 0:
        win = pk_pos[1]
    else:
        win = -1
    collected = 2 * min(com)
    pills = [None if not folded[k] else {"t": "Fold", "c": "f"} for k in (0, 1)]
    best = []
    if h["showdown"] and len(board) == 5:
        sc = [best5(holes[k] + board) for k in (0, 1)]
        for k in (0, 1):
            cat, det = hand_name(sc[k][0])
            won = win == -1 or pk_pos[k] == win
            pills[k] = {"t": cat, "d": det, "c": "w" if won else "l"}
        winners = [k for k in (0, 1) if win == -1 or pk_pos[k] == win]
        ids = set()
        for k in winners:
            for c in sc[k][1]:
                if c in board:
                    ids.add(f"b{board.index(c)}")
                for kk in (0, 1):
                    if c in holes[kk]:
                        ids.add(f"p{pk_pos[kk]}{holes[kk].index(c)}")
        best = sorted(ids)
    pot += bets[0] + bets[1]
    bets[0] = bets[1] = 0
    score_after = [score_before[0] + adj[pos_pk[0]], score_before[1] + adj[pos_pk[1]]]
    eq = None
    s = {"h": hi, "k": "award", "st": by_pos(final), "bt": [0, 0], "pot": 0, "nb": nb, "fd": by_pos(folded),
         "pl": by_pos(pills), "cl": by_pos(last_call), "eq": None, "sc": [round(x, 2) for x in score_after],
         "sw": swept, "win": {"pos": win, "amt": collected, "best": best}}
    steps.append(s)

    info = {"n": h["hand_index"] + 1, "holes": [holes[pos_pk[0]], holes[pos_pk[1]]], "board": board,
            "sb": pk_pos[1], "sd": bool(h["showdown"]), "ai": allin is not None}
    return info, steps


def match_block(run_dir, match_id=None, hands=None, table=None, label="", h0=0, m=0) -> dict:
    """Um confronto: os jogadores, as mãos e os passos; o placar é a soma do allin_adjusted (fichas)."""
    run_dir = Path(run_dir).resolve()
    manifest = json.loads((run_dir / "manifest.json").read_text()) if (run_dir / "manifest.json").exists() else {}
    table = table if table is not None else json.loads(PLAYERS.read_text())
    allh = load_hands(run_dir)
    if not allh:
        raise SystemExit(f"nenhuma mão em {run_dir}")
    if match_id is None:
        match_id = allh[0]["match_id"]
    mh = sorted((h for h in allh if h["match_id"] == match_id), key=lambda h: h["hand_index"])
    if not mh:
        raise SystemExit(f"o confronto {match_id} não está em {run_dir}")

    a_id, b_id = match_id.split("__vs__") if "__vs__" in match_id else mh[0]["players"]
    meta = {pid: player_meta(pid, manifest, table) for pid in (a_id, b_id)}
    # embaixo fica o modelo pequeno (a cadeira "da casa", como nos clientes online); sem ele, o primeiro do confronto
    bot_id = b_id if meta[b_id]["small"] and not meta[a_id]["small"] else a_id
    top_id = b_id if bot_id == a_id else a_id
    pos_of_id = {top_id: 0, bot_id: 1}

    bb_size = 100
    for h in mh:
        f = next((a for a in h["actions"] if a["street"] == "preflop"), None)
        if f:
            bb_size = f["opp_bet"] if f["seat"] == "SB" else f["my_bet"]
            break

    want = None if hands is None else {int(x) for x in hands}
    score = [0.0, 0.0]
    pay = [0, 0]
    infos, steps = [], []
    for h in mh:
        if want is None or h["hand_index"] in want:
            info, st = hand_steps(h, h0 + len(infos), pos_of_id, score, bb_size)
            info["m"] = m
            infos.append(info)
            steps.extend(st)
        pk_pos = [pos_of_id[h["players"][0]], pos_of_id[h["players"][1]]]
        for k in (0, 1):
            score[pk_pos[k]] += h["allin_adjusted"][k]
            pay[pk_pos[k]] += h["payoffs"][k]
    # quem ganha o confronto: mais allin_adjusted; empate, mais fichas de verdade
    ids = [top_id, bot_id]
    w = max((0, 1), key=lambda k: (round(score[k], 6), pay[k], -k))
    deals = manifest.get("config", {}).get("deals")
    planned = 2 * deals if deals else len(mh)
    match = {"id": match_id, "label": label, "run": run_dir.name, "pl": [meta[top_id], meta[bot_id]],
             "ids": [a_id, b_id], "total": max(planned, len(mh)), "played": len(mh), "done": len(mh) >= planned,
             "bb": bb_size,
             "score": {ids[k]: round(score[k], 2) for k in (0, 1)}, "winner": ids[w]}
    return {"match": match, "hands": infos, "steps": steps, "bb": bb_size}


def write_html(data: dict, out: Path) -> Path:
    doms = [p.get("brand") for m in data["matches"] for p in m["pl"]]
    blob = json.dumps(data, ensure_ascii=False, separators=(",", ":")).replace("</", "<\\/")
    html = (TEMPLATE.replace("__FONTS__", font_faces()).replace("__LOGOS__", logo_css(doms))
            .replace("__DATA__", blob))
    out = Path(out)
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(html)
    return out


def build(run_dir, match_id=None, out=None, hands=None, players=None) -> Path:
    """Replay de um confronto (hands = subconjunto de hand_index, p. ex. os maiores potes para o vídeo)."""
    table = json.loads(Path(players or PLAYERS).read_text())
    b = match_block(run_dir, match_id, hands, table)
    data = {"bb": b["bb"], "matches": [b["match"]], "hands": b["hands"], "steps": b["steps"], "bracket": None}
    out = out or HERE / "out" / f"{Path(run_dir).resolve().name}__{b['match']['id']}.html"
    return write_html(data, out)


def build_bracket(dirs, out, players=None, note=None) -> Path:
    """O mata-mata de 4: semifinal 1, semifinal 2 e a final (se já existir), com o quadro antes de cada
    confronto e o campeão no fim. Todas as mãos de cada confronto, em ordem."""
    table = json.loads(Path(players or PLAYERS).read_text())
    labels = ["Semifinal 1", "Semifinal 2", "Final"]
    blocks = []
    for k, d in enumerate(dirs[:3]):
        if d is None or not (Path(d) / "hands.jsonl").exists():
            continue
        blocks.append(match_block(d, None, None, table, labels[k], sum(len(b["hands"]) for b in blocks), len(blocks)))
    if not blocks:
        raise SystemExit("nenhum confronto com mãos")
    matches = [b["match"] for b in blocks]
    hands, steps = [], []

    def card(stage):
        # o quadro: por baixo fica a mão seguinte (ou a última, no fim)
        h = len(hands) if len(hands) < total else total - 1
        steps.append({"k": "bkt", "b": stage, "h": h, "cl": [None, None]})

    total = sum(len(b["hands"]) for b in blocks)
    for k, b in enumerate(blocks):
        card(k)
        hands.extend(b["hands"])
        steps.extend(b["steps"])
    if len(blocks) == 3 and matches[2]["done"]:
        card(3)
    elif len(blocks) == 3:
        print(f"a final tem {matches[2]['played']} de {matches[2]['total']} mãos: sem o quadro do campeão", flush=True)
    else:
        card(len(blocks))  # a final ainda não foi jogada: o quadro mostra quem vai para ela
    metas = {}
    for mt in matches:
        for pm in mt["pl"]:
            metas[pm["id"]] = pm
    data = {"bb": blocks[0]["bb"], "matches": matches, "hands": hands, "steps": steps,
            "bracket": {"players": metas, "note": note or ""}}
    return write_html(data, out)


def build_duel(run_dir, out, players=None, note=None, match_id=None, intro=False) -> Path:
    """Um confronto só, inteiro: todas as mãos em ordem e o cartão do vencedor com o placar final e uma linha
    discreta (note) para declarar como o run foi escolhido. Sem cartão de abertura por padrão (30/11, o Gui
    pediu para tirar); intro=True devolve o cartão com os dois jogadores."""
    table = json.loads(Path(players or PLAYERS).read_text())
    b = match_block(run_dir, match_id, None, table)
    steps = ([{"k": "bkt", "b": "intro", "h": 0, "cl": [None, None]}] if intro else []) + b["steps"]
    steps.append({"k": "bkt", "b": "end", "h": len(b["hands"]) - 1, "cl": [None, None]})
    if not b["match"]["done"]:
        print(f"o confronto tem {b['match']['played']} de {b['match']['total']} mãos", flush=True)
    data = {"bb": b["bb"], "matches": [b["match"]], "hands": b["hands"], "steps": steps, "bracket": None,
            "duel": {"note": note or ""}}
    return write_html(data, out)


TEMPLATE = (HERE / "template.html").read_text() if (HERE / "template.html").exists() else ""


def main():
    ap = argparse.ArgumentParser(description="Replay HTML de um confronto heads-up.")
    ap.add_argument("run_dir", type=Path)
    ap.add_argument("--match", help="a__vs__b (padrão: o primeiro do arquivo)")
    ap.add_argument("--hands", help="hand_index separados por vírgula, p. ex. 0,1,5")
    ap.add_argument("--out", type=Path)
    ap.add_argument("--players", type=Path, help="outro players.json (padrão: replay/players.json)")
    args = ap.parse_args()
    hands = [int(x) for x in args.hands.split(",") if x.strip()] if args.hands else None
    print(build(args.run_dir, args.match, args.out, hands, args.players))


if __name__ == "__main__":
    main()
