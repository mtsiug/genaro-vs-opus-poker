"""O Genaro Poker (ou outro modelo pequeno) jogando pelo prompt do PokerSI num llama-server local.

Igual ao app: prompt do PokerSI, gramática GBNF com só os lances legais, pensamento desligado, amostragem da
persona (temperatura 0,6-0,9, top-k 40, top-p 0,95), até 96 tokens. A semente vem do HoldemBench, então a mesma
decisão sai igual numa nova execução. Custo de API zero.
"""

from __future__ import annotations

import json
import time
from typing import Any

import httpx

from holdembench.engine import Decision, Observation
from holdembench.pokersi import DEFAULT_PERSONA, situation, to_label

INVALID = "__invalid__"


class PokerSIAgent:
    kind = "pokersi_local"

    def __init__(self, name: str, base_url: str, model: str, *, retries: int = 2, timeout_s: float = 120.0) -> None:
        self.name = name
        self.model = model
        self.base_url = base_url.rstrip("/")
        self.retries = retries
        self.http = httpx.AsyncClient(base_url=self.base_url, timeout=httpx.Timeout(timeout_s, connect=10))

    def describe(self) -> dict[str, Any]:
        p = DEFAULT_PERSONA
        return {"name": self.name, "kind": self.kind, "model": self.model, "base_url": self.base_url,
                "prompt": "PokerSI (bradflaugher/PokerSI@5654b7b llm/PokerPrompt.kt), big blind 10",
                "persona": {"name": p.name, "style": p.style_words, "temperature": round(p.temperature, 4)},
                "sampling": {"top_k": 40, "top_p": 0.95, "max_tokens": 96}}

    async def act(self, obs: Observation) -> Decision:
        sit = situation(obs)
        payload = {
            "model": self.model,
            "messages": [{"role": "system", "content": sit.system}, {"role": "user", "content": sit.user}],
            "grammar": sit.grammar,
            "temperature": round(DEFAULT_PERSONA.temperature, 4),
            "top_k": 40,
            "top_p": 0.95,
            "max_tokens": 96,
            "seed": obs.rng_seed,
            "chat_template_kwargs": {"enable_thinking": False},
        }
        meta: dict[str, Any] = {"model": self.model, "cost": 0.0, "strength": sit.strength.label,
                                "advice": sit.advice}
        started = time.perf_counter()
        content = ""
        for attempt in range(self.retries + 1):
            meta["attempts"] = attempt + 1
            try:
                r = await self.http.post("/v1/chat/completions", json=payload)
                body = r.json()
                if r.status_code >= 400:
                    meta["error"] = f"HTTP {r.status_code}: {json.dumps(body)[:200]}"
                    continue
                content = body["choices"][0]["message"].get("content") or ""
                usage = body.get("usage") or {}
                meta["usage"] = {"input_tokens": usage.get("prompt_tokens"), "output_tokens": usage.get("completion_tokens")}
                meta.pop("error", None)
                break
            except (httpx.HTTPError, ValueError, KeyError, IndexError) as exc:
                meta["error"] = f"{type(exc).__name__}: {exc}"
        meta["latency_s"] = round(time.perf_counter() - started, 3)
        meta["raw"] = content[:200]
        if "error" in meta:
            meta["provider_error"] = True  # servidor local fora do ar: a mão é anulada e refeita
            return Decision(INVALID, meta=_slim(meta))
        label = None
        try:
            obj = json.loads(content)
            label = to_label(obs, str(obj.get("action", "")), obj.get("amount"), sit.scale)
        except ValueError:
            pass
        if label is None:
            meta["error"] = f"unparseable answer: {content[:120]!r}"
        return Decision(label or INVALID, meta=_slim(meta))


def _slim(meta: dict[str, Any]) -> dict[str, Any]:
    usage = meta.pop("usage", None) or {}
    meta["in_tok"] = usage.get("input_tokens")
    meta["out_tok"] = usage.get("output_tokens")
    return meta
