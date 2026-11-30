"""O prompt do PokerSI, portado do Kotlin para Python, para o Genaro jogar no formato em que foi treinado.

Fonte: github.com/bradflaugher/PokerSI (MIT), commit 5654b7b:
  llm/PokerPrompt.kt  (system, situação, força da mão, "Advice")
  llm/PokerGrammar.kt (cardápio de ações e gramática GBNF)
  llm/Persona.kt      (estilo em palavras e temperatura)
  engine/HandEvaluator.kt (descrição da mão: "Pocket Kings", "Pair of Nines, flush draw")
  engine/Hand.kt      (linhas do histórico: "Mo raises to 60")

Só o Texas Hold'em heads-up. As peculiaridades do app foram mantidas de propósito (por exemplo, "Ace high, flush
draw" conta como "very strong" porque contém "flush"): o Genaro aprendeu com esses prompts exatamente assim.
"""

from __future__ import annotations

import itertools
import math
from dataclasses import dataclass
from enum import IntEnum

from holdembench.engine import Observation

RANK_VALUE = {r: i + 2 for i, r in enumerate("23456789TJQKA")}
LABEL = {2: "Two", 3: "Three", 4: "Four", 5: "Five", 6: "Six", 7: "Seven", 8: "Eight", 9: "Nine", 10: "Ten",
         11: "Jack", 12: "Queen", 13: "King", 14: "Ace"}
PLURAL = {2: "Twos", 3: "Threes", 4: "Fours", 5: "Fives", 6: "Sixes", 7: "Sevens", 8: "Eights", 9: "Nines",
          10: "Tens", 11: "Jacks", 12: "Queens", 13: "Kings", 14: "Aces"}

GAME_LINE = ("Game: No-limit Texas Hold'em. Each player has 2 private hole cards; up to 5 community cards. "
             "Best 5-card hand from any combination of hole and board cards wins.")
STREET_NAME = {"preflop": "Pre-flop", "flop": "Flop", "turn": "Turn", "river": "River"}
HISTORY_LINES = 10


class Cat(IntEnum):
    HIGH_CARD = 0
    PAIR = 1
    TWO_PAIR = 2
    THREE_OF_A_KIND = 3
    STRAIGHT = 4
    FLUSH = 5
    FULL_HOUSE = 6
    FOUR_OF_A_KIND = 7
    STRAIGHT_FLUSH = 8


class Strength(IntEnum):
    WEAK = 0
    MEDIUM = 1
    GOOD = 2
    STRONG = 3
    VERY_STRONG = 4

    @property
    def label(self) -> str:
        return self.name.lower().replace("_", " ")


@dataclass(frozen=True)
class Persona:
    name: str
    bio: str
    voice: str
    tightness: float
    aggression: float
    bluffiness: float

    @property
    def temperature(self) -> float:
        return min(0.9, max(0.6, 0.6 + 0.3 * (self.bluffiness + self.aggression) / 2))

    @property
    def style_words(self) -> str:
        def scale(v: float, *words: str) -> str:
            return words[_round_half_up(min(1.0, max(0.0, v)) * (len(words) - 1))]

        return ", ".join([
            scale(self.tightness, "very loose (plays almost any hand)", "loose", "selective", "tight",
                  "very tight (folds weak hands)"),
            scale(self.aggression, "passive (prefers to check and call)", "fairly passive", "balanced", "aggressive",
                  "very aggressive (loves to bet and raise)"),
            scale(self.bluffiness, "never bluffs", "rarely bluffs", "bluffs sometimes", "bluffs often",
                  "bluffs all the time"),
        ])


# Um jogador sólido (tight, agressivo, blefa às vezes), com uma das vozes do próprio PokerSI (Personas.kt).
# Com bluffiness <= 0.6 o prompt não traz a sugestão de blefe.
DEFAULT_PERSONA = Persona(
    name="Captain Barnacle",
    bio="A retired pirate who swapped treasure maps for playing cards.",
    voice="a pirate: says arr, matey, ahoy and talks about doubloons and the seven seas",
    tightness=0.75, aggression=0.75, bluffiness=0.5,
)
OPPONENT_NAME = "Dusty Boots"


def _round_half_up(x: float) -> int:
    return math.floor(x + 0.5)


# ------------------------------------------------------------------ avaliação e descrição da mão

def _v(card: str) -> int:
    return RANK_VALUE[card[0].upper()]


def _eval5(cards: tuple[str, ...]) -> tuple[Cat, list[int]]:
    vals = sorted((_v(c) for c in cards), reverse=True)
    suits = [c[1] for c in cards]
    counts: dict[int, int] = {}
    for v in vals:
        counts[v] = counts.get(v, 0) + 1
    groups = sorted(counts.items(), key=lambda kv: (kv[1], kv[0]), reverse=True)
    flush = len(set(suits)) == 1
    uniq = sorted(set(vals), reverse=True)
    straight_high = None
    if len(uniq) == 5:
        if uniq[0] - uniq[4] == 4:
            straight_high = uniq[0]
        elif uniq == [14, 5, 4, 3, 2]:
            straight_high = 5
    if straight_high and flush:
        return Cat.STRAIGHT_FLUSH, [straight_high]
    if groups[0][1] == 4:
        return Cat.FOUR_OF_A_KIND, [groups[0][0], groups[1][0]]
    if groups[0][1] == 3 and groups[1][1] == 2:
        return Cat.FULL_HOUSE, [groups[0][0], groups[1][0]]
    if flush:
        return Cat.FLUSH, vals
    if straight_high:
        return Cat.STRAIGHT, [straight_high]
    if groups[0][1] == 3:
        return Cat.THREE_OF_A_KIND, [groups[0][0]] + [g[0] for g in groups[1:]]
    if groups[0][1] == 2 and groups[1][1] == 2:
        return Cat.TWO_PAIR, [groups[0][0], groups[1][0], groups[2][0]]
    if groups[0][1] == 2:
        return Cat.PAIR, [groups[0][0]] + [g[0] for g in groups[1:]]
    return Cat.HIGH_CARD, vals


def best_hand(cards: list[str]) -> tuple[Cat, list[int]]:
    return max((_eval5(combo) for combo in itertools.combinations(cards, 5)), key=lambda t: (t[0], t[1]))


def _describe_score(cat: Cat, r: list[int]) -> str:
    if cat == Cat.HIGH_CARD:
        return f"{LABEL[r[0]]} high"
    if cat == Cat.PAIR:
        return f"Pair of {PLURAL[r[0]]}"
    if cat == Cat.TWO_PAIR:
        return f"Two Pair, {PLURAL[r[0]]} and {PLURAL[r[1]]}"
    if cat == Cat.THREE_OF_A_KIND:
        return f"Three of a Kind, {PLURAL[r[0]]}"
    if cat == Cat.STRAIGHT:
        return f"Straight, {LABEL[r[0]]} high"
    if cat == Cat.FLUSH:
        return f"Flush, {LABEL[r[0]]} high"
    if cat == Cat.FULL_HOUSE:
        return f"Full House, {PLURAL[r[0]]} full of {PLURAL[r[1]]}"
    if cat == Cat.FOUR_OF_A_KIND:
        return f"Four of a Kind, {PLURAL[r[0]]}"
    return "Royal Flush" if r[0] == 14 else f"Straight Flush, {LABEL[r[0]]} high"


def describe_start(hole: list[str]) -> str:
    a, b = sorted(hole, key=_v, reverse=True)
    if _v(a) == _v(b):
        return f"Pocket {PLURAL[_v(a)]}"
    return f"{LABEL[_v(a)]}-{LABEL[_v(b)]} " + ("suited" if a[1] == b[1] else "offsuit")


def _draws(hole: list[str], board: list[str]) -> list[str]:
    allc = hole + board
    out: list[str] = []
    best_suit = max(sum(1 for c in allc if c[1] == s) for s in "cdhs")
    if best_suit == 4:
        out.append("flush draw")
    elif best_suit == 3 and len(allc) <= 3:
        out.append("three to a flush")
    mask = 0
    for c in allc:
        mask |= 1 << _v(c)
        if _v(c) == 14:
            mask |= 1 << 1
    open_ended = gutshot = False
    for v in range(1, 12):
        w4 = 0b1111 << v
        if mask & w4 == w4 and v - 1 >= 1 and v + 4 <= 14:
            open_ended = True
        w5 = 0b11111 << v
        if v + 4 <= 14 and bin(mask & w5).count("1") == 4:
            gutshot = True
    if open_ended:
        out.append("open-ended straight draw")
    elif gutshot and len(allc) >= 4:
        out.append("straight draw")
    return out


def describe(hole: list[str], board: list[str], more_cards_to_come: bool) -> str:
    if not board:
        return describe_start(hole)
    cat, ranks = best_hand(hole + board)
    made = _describe_score(cat, ranks)
    if not more_cards_to_come or cat >= Cat.STRAIGHT:
        return made
    draws = _draws(hole, board)
    return made if not draws else f"{made}, {' and '.join(draws)}"


def _preflop_strength(hole: list[str]) -> Strength:
    a, b = (_v(c) for c in hole)
    hi, lo = max(a, b), min(a, b)
    score = hi + lo
    if hi == lo:
        score += 12 + hi
    if hole[0][1] == hole[1][1]:
        score += 2
    if 1 <= hi - lo <= 2:
        score += 1
    if hi == lo:
        pair = Strength.VERY_STRONG if hi >= 11 else Strength.STRONG if hi >= 8 else Strength.MEDIUM
    else:
        pair = Strength.WEAK
    by_score = (Strength.VERY_STRONG if score >= 34 else Strength.STRONG if score >= 26 else
                Strength.GOOD if score >= 23 else Strength.MEDIUM if score >= 20 else Strength.WEAK)
    return max(pair, by_score)


def _pair_rank(m: str) -> int | None:
    for v in range(2, 15):
        p = PLURAL[v].lower()
        if f"pair of {p}" in m or f"pocket {p}" in m:
            return v
    return None


def strength(hole: list[str], board: list[str], more_cards_to_come: bool) -> tuple[str, Strength]:
    made = describe(hole, board, more_cards_to_come)
    if not board and "of a kind" not in made.lower():
        return made, _preflop_strength(hole)
    m = made.lower()
    if any(k in m for k in ("royal", "straight flush", "four of a kind", "quads", "full house", "flush", "straight")):
        return made, Strength.VERY_STRONG
    if any(k in m for k in ("three of a kind", "trips", "set of", "two pair")):
        return made, Strength.STRONG
    if "pair" in m:
        return made, Strength.GOOD if (_pair_rank(m) or 0) >= 11 else Strength.MEDIUM
    return made, Strength.WEAK


# ------------------------------------------------------------------ do HoldemBench para o PokerSI

@dataclass(frozen=True)
class MenuItem:
    word: str            # fold, check, call, raise, allin
    amount: int          # em fichas do PokerSI (escaladas)
    lo: int | None = None
    hi: int | None = None


@dataclass
class Situation:
    """A decisão do HoldemBench na escala de fichas do PokerSI (blinds 5/10 em vez de 50/100)."""

    scale: float
    menu: list[MenuItem]
    user: str
    system: str
    grammar: str
    strength: Strength
    advice: str


def _s(x: float, k: float) -> int:
    return _round_half_up(x * k)


def action_menu(obs: Observation, k: float) -> list[MenuItem]:
    labels = {o.kind: o for o in obs.options}
    sized = [o.to for o in obs.options if o.kind in ("bet", "raise") and o.to is not None]
    allin = next((o for o in obs.options if o.kind == "all_in"), None)
    items: list[MenuItem] = []
    if "fold" in labels and "check" not in labels:
        items.append(MenuItem("fold", 0))
    if "check" in labels:
        items.append(MenuItem("check", 0))
    if "call" in labels:
        items.append(MenuItem("call", _s(min(obs.to_call, obs.stack), k)))
    if allin is not None and allin.to is not None:
        hi = _s(allin.to, k)
        lo = _s(min(sized), k) if sized else hi
        if lo < hi:
            items.append(MenuItem("raise", lo, lo, hi))
        items.append(MenuItem("allin", hi))
    return items or [MenuItem("check", 0)]


def advice(st: Strength, menu: list[MenuItem], to_call: int, pot: int, persona: Persona) -> str:
    words = [m.word for m in menu]
    facing = to_call > 0
    big = facing and to_call * 3 > pot
    passive = "call" if facing else "check"
    aggressive = "raise" if "raise" in words else "allin" if "allin" in words else passive
    if st >= Strength.STRONG:
        usual = aggressive
    elif st == Strength.GOOD:
        usual = passive if facing else aggressive
    elif st == Strength.MEDIUM:
        usual = "fold" if big else passive
    else:
        usual = "fold" if facing else "check"
    if usual not in words:
        usual = words[0]
    bluff = persona.bluffiness > 0.6 and st <= Strength.MEDIUM and aggressive != passive
    return f'Advice: "{usual}".' + (f' A bluffer like you might "{aggressive}" instead.' if bluff else "")


def _history(obs: Observation, k: float, me: str, opp: str) -> list[str]:
    rules = obs.rules
    name = {obs.seat: me, ("BB" if obs.seat == "SB" else "SB"): opp}
    lines = [f"Hand #{obs.hand_index + 1}: Texas Hold'em, {name['SB']} has the button",
             f"{name['SB']} posts the small blind {_s(rules.small_blind, k)}",
             f"{name['BB']} posts the big blind {_s(rules.big_blind, k)}"]
    committed = {"SB": rules.small_blind, "BB": rules.big_blind}
    street, street_bet = "preflop", rules.big_blind
    board_len = {"flop": 3, "turn": 4, "river": 5}
    for e in obs.history:
        if e.street != street:
            street, street_bet = e.street, 0
            lines.append(f"{STREET_NAME[street]}: {' '.join(obs.board[:board_len[street]])}")
        who = name[e.seat]
        committed[e.seat] += e.added
        all_in = committed[e.seat] >= rules.stack
        note = " and is all-in" if all_in else ""
        if e.kind == "fold":
            lines.append(f"{who} folds")
        elif e.kind == "check":
            lines.append(f"{who} checks")
        elif e.kind == "call":
            lines.append(f"{who} calls {_s(e.added, k)}{note}")
        else:
            total = e.to or 0
            verb = f"bets {_s(total, k)}" if street_bet == 0 else f"raises to {_s(total, k)}"
            street_bet = total
            lines.append(f"{who} {verb}{note}")
    if obs.street != street and obs.street in board_len:
        lines.append(f"{STREET_NAME[obs.street]}: {' '.join(obs.board[:board_len[obs.street]])}")
    return lines[-HISTORY_LINES:]


def _int_range(lo: int, hi: int) -> str:
    """GBNF com exatamente os inteiros lo..hi (PokerGrammar.intRange)."""
    def same_length(a: str, b: str) -> list[list[tuple[int, int]]]:
        if not a:
            return [[]]
        a0, b0, ar, br = int(a[0]), int(b[0]), a[1:], b[1:]
        if a0 == b0:
            return [[(a0, a0), *p] for p in same_length(ar, br)]
        out: list[list[tuple[int, int]]] = []
        low_full, high_full = all(c == "0" for c in ar), all(c == "9" for c in br)
        if not low_full:
            out += [[(a0, a0), *p] for p in same_length(ar, "9" * len(ar))]
        mid_lo, mid_hi = (a0 if low_full else a0 + 1), (b0 if high_full else b0 - 1)
        if mid_lo <= mid_hi:
            out.append([(mid_lo, mid_hi)] + [(0, 9)] * len(ar))
        if not high_full:
            out += [[(b0, b0), *p] for p in same_length("0" * len(br), br)]
        return out

    pats: list[list[tuple[int, int]]] = []
    start = lo
    while start <= hi:
        digits = len(str(start))
        end = min(hi, 10 ** digits - 1)
        pats += same_length(str(start), str(end))
        start = end + 1
    alts = [" ".join(f'"{a}"' if a == b else f"[{a}-{b}]" for a, b in p) for p in pats]
    return alts[0] if len(alts) == 1 else "( " + " | ".join(alts) + " )"


def grammar(menu: list[MenuItem]) -> str:
    """Gramática sem a fala ("say"): o Genaro joga calado, como nos turnos quietos do app."""
    alts = []
    for m in menu:
        head = '"\\"' + m.word + '\\", \\"amount\\": '
        alts.append(f'{head}" {_int_range(m.lo, m.hi)}' if m.lo is not None and m.hi is not None
                    else f'{head}{m.amount}"')
    lines = ['root ::= "{\\"action\\": " action "}"', "action ::= " + " | ".join(alts),
             "say ::= sayc+", 'sayc ::= [^"\\\\\\x00-\\x1F]']
    return "\n".join(lines) + "\n"


def system_prompt(p: Persona) -> str:
    return "\n".join([
        f"You are {p.name}, a character playing poker at a friendly game night. {p.bio}",
        f"You talk like {p.voice}.",
        f"Your playing style: {p.style_words}.",
        "",
        "Each turn you see the table and answer with one JSON object only:",
        '{"action": "<one legal action>", "amount": <chips>, "say": "<table talk>"}',
        '"say" is your table talk: one short, funny sentence in your voice, under 12 words, different every time. Family friendly.',
        "Talk like a sly card player: tease, boast, joke, or bluff about how you feel. Your cards are a secret: never name a card or your hand.",
        'Leave "say" out on turns when you are told to stay quiet.',
    ])


def situation(obs: Observation, persona: Persona = DEFAULT_PERSONA, opponent: str = OPPONENT_NAME,
              big_blind: int = 10) -> Situation:
    """O prompt completo do PokerSI para esta decisão, com as fichas escaladas para big blind = ``big_blind``."""
    k = big_blind / obs.rules.big_blind
    menu = action_menu(obs, k)
    river = obs.street == "river"
    hand, st = strength(obs.hole, obs.board, more_cards_to_come=not river)
    pot, to_call = _s(obs.pot, k), _s(min(obs.to_call, obs.stack), k)
    lines = [GAME_LINE,
             f"Hand #{obs.hand_index + 1}, {STREET_NAME[obs.street]}. Big blind {big_blind}.",
             "Cards: rank then suit (A K Q J T 9...2; s=spades h=hearts d=diamonds c=clubs).",
             f"Your cards: {' '.join(obs.hole)}"]
    if obs.board:
        lines.append(f"Board: {' '.join(obs.board)}")
    lines.append(f"Your hand: {hand} ({st.label})")
    in_pot = f" ({_s(obs.my_bet, k)} already bet this round)" if obs.my_bet > 0 else ""
    lines.append(f"Pot: {pot}. You have {_s(obs.stack, k)} chips{in_pot}.")
    if to_call > 0:
        odds = _round_half_up(100.0 * to_call / (pot + to_call))
        lines.append(f"To call: {to_call} (call {to_call} to win {pot + to_call}: you need to win {odds}% of the time).")
    else:
        lines.append("Nobody has bet: you can check for free.")
    opp_seat_is_button = obs.seat == "BB"
    if obs.opp_stack == 0:
        state = "ALL IN"
    else:
        state = f"{_s(obs.opp_stack, k)} chips" + (f", bet {_s(obs.opp_bet, k)} this round" if obs.opp_bet > 0 else "")
    lines += ["Opponents:", f"- {opponent}{' (dealer)' if opp_seat_is_button else ''}: {state}"]
    hist = _history(obs, k, persona.name, opponent)
    if hist:
        lines.append("This hand so far:")
        lines += [f"- {h}" for h in hist]
    lines.append("Legal actions (pick exactly one):")
    for m in menu:
        if m.lo is not None:
            detail = f"amount = your total bet this round, {m.lo} to {m.hi}"
        elif m.word == "allin":
            detail = f"bet all your chips, amount {m.amount}"
        else:
            detail = f"amount {m.amount}"
        lines.append(f'- "{m.word}" ({detail})')
    lines.append('Stay quiet this turn: no "say".')
    adv = advice(st, menu, to_call, pot, persona)
    lines.append(f"Your hand is {st.label}. {adv}")
    lines.append(f"Your move, {persona.name}?")
    return Situation(scale=k, menu=menu, user="\n".join(lines), system=system_prompt(persona),
                     grammar=grammar(menu), strength=st, advice=adv)


def to_label(obs: Observation, word: str, amount: int | float | None, k: float) -> str | None:
    """A resposta do Genaro ("raise", 120) para um rótulo do cardápio do HoldemBench (a aposta mais próxima)."""
    opts = {o.kind: o for o in obs.options}
    if word in ("fold", "check", "call"):
        if word in opts:
            return opts[word].label
        return opts["check"].label if word == "fold" and "check" in opts else None
    if word == "allin":
        return opts["all_in"].label if "all_in" in opts else None
    if word == "raise" and amount is not None:
        target = float(amount) / k
        sized = [o for o in obs.options if o.kind in ("bet", "raise", "all_in") and o.to is not None]
        if not sized:
            return None
        return min(sized, key=lambda o: abs(o.to - target)).label
    return None


def hint_line(obs: Observation) -> str:
    """A mesma dica que o Genaro recebe, em texto para os LLMs (paridade de informação)."""
    hand, st = strength(obs.hole, obs.board, more_cards_to_come=obs.street != "river")
    menu = action_menu(obs, 1.0)
    adv = advice(st, menu, min(obs.to_call, obs.stack), obs.pot, DEFAULT_PERSONA)
    word = adv.split('"')[1]
    usual = {"raise": "bet/raise", "allin": "all-in"}.get(word, word)
    return (f"Rule-of-thumb hint (the same one the opponent gets; you may ignore it): your hand is {hand} "
            f"({st.label}); the usual play would be {usual}.")
