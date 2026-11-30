"""Claude (Anthropic) e GPT (OpenAI) chamados direto, sem OpenRouter, com o mesmo teto de gasto do HoldemBench.

Cada chamada reserva o pior custo antes de sair, acerta pelo uso real (tokens x preço de tabela) e vai para o
diário calls.jsonl, como no providers.py original. Falha de transporte vira ``provider_error`` (a mão é anulada
e refeita na retomada); resposta ruim do modelo conta contra o modelo. Cinco falhas seguidas param a execução.

As chaves vêm só do ambiente (ANTHROPIC_API_KEY, OPENAI_API_KEY); o `holdembench run` carrega o .env da pasta atual.
"""

from __future__ import annotations

import asyncio
import json
import os
import time
from typing import Any

import anthropic
import openai

from holdembench.providers import Budget, Journal, ProviderDownError, parse_answer


# US$ por milhão de tokens (entrada, entrada em cache, saída). Fontes: skill claude-api (2026-11-03) e
# developers.openai.com/api/docs/pricing (Standard, contexto curto), consultadas em 30/11/2026.
PRICES: dict[str, tuple[float, float, float]] = {
    "claude-opus-5-5": (4.00, 0.20, 20.00),
    "claude-sonnet-5-5": (2.00, 0.10, 10.00),
    "claude-haiku-5-5": (0.10, 0.01, 0.50),
    "gpt-6.2-astra": (8.00, 0.40, 40.00),
    "gpt-6.2-sol": (2.00, 0.10, 10.00),
    "gpt-6-luna": (0.10, 0.01, 0.50),
}


def _load_key(name: str) -> str:
    if os.environ.get(name):
        return os.environ[name]
    msg = f"{name} não encontrada no ambiente (ponha no .env da pasta, ver .env.example)"
    raise RuntimeError(msg)


class DirectHub:
    """Orçamento, diário e os dois clientes, compartilhados por todos os jogadores da execução."""

    def __init__(self, budget: Budget, journal: Journal) -> None:
        self.budget = budget
        self.journal = journal
        self._anthropic: anthropic.AsyncAnthropic | None = None
        self._openai: openai.AsyncOpenAI | None = None

    @property
    def anthropic(self) -> anthropic.AsyncAnthropic:
        if self._anthropic is None:
            self._anthropic = anthropic.AsyncAnthropic(api_key=_load_key("ANTHROPIC_API_KEY"), max_retries=4, timeout=600)
        return self._anthropic

    @property
    def openai(self) -> openai.AsyncOpenAI:
        if self._openai is None:
            self._openai = openai.AsyncOpenAI(api_key=_load_key("OPENAI_API_KEY"), max_retries=4, timeout=600)
        return self._openai

    async def aclose(self) -> None:
        if self._anthropic is not None:
            await self._anthropic.close()
        if self._openai is not None:
            await self._openai.close()


def _schema(labels: list[str]) -> dict[str, Any]:
    return {
        "type": "object",
        "properties": {"action": {"type": "string", "enum": labels}, "equity": {"type": "integer"}},
        "required": ["action", "equity"],
        "additionalProperties": False,
    }


class _DirectClient:
    provider = ""

    def __init__(self, hub: DirectHub, model: str, *, effort: str = "high", max_tokens: int = 16000,
                 max_cost_per_call: float = 0.5, concurrency: int = 6, **_: Any) -> None:
        if model not in PRICES:
            msg = f"sem preço para {model}: acrescente em direct.PRICES"
            raise ValueError(msg)
        self.hub = hub
        self.model = model
        self.effort = effort
        self.max_tokens = max_tokens
        self.max_cost_per_call = max_cost_per_call
        self.sem = asyncio.Semaphore(concurrency)
        self.consecutive_failures = 0
        # o que o ChatAgent.describe() lê
        self.reasoning = {"effort": effort}
        self.structured = "json_schema"
        self.extra = {"provider": self.provider, "prices_per_mtok": PRICES[model]}

    def cost(self, tin: int, cached: int, tout: int) -> float:
        p_in, p_cache, p_out = PRICES[self.model]
        return ((tin - cached) * p_in + cached * p_cache + tout * p_out) / 1e6

    async def _call(self, system: str, user: str, labels: list[str]) -> dict[str, Any]:
        raise NotImplementedError

    async def decide(self, system: str, user: str, labels: list[str], tag: dict[str, Any]
                     ) -> tuple[str | None, float | None, dict[str, Any]]:
        if self.consecutive_failures >= 5:
            msg = f"{self.model}: {self.consecutive_failures} falhas seguidas, parando"
            raise ProviderDownError(msg)
        budget = self.hub.budget
        meta: dict[str, Any] = {"model": self.model, "attempts": 1, "cost": 0.0}
        async with self.sem:
            await budget.reserve(self.max_cost_per_call)
            started = time.perf_counter()
            out: dict[str, Any] = {}
            error: str | None = None
            status: int | None = None
            try:
                out = await self._call(system, user, labels)
            except (anthropic.APIError, openai.APIError, TimeoutError) as exc:
                error = f"{type(exc).__name__}: {str(exc)[:300]}"
                status = getattr(exc, "status_code", None)
            latency = round(time.perf_counter() - started, 3)
            cost = out.get("cost")
            # recusa explícita 4xx não é cobrada; erro sem uso conhecido fica com a reserva (conta a mais)
            if cost is None and status is not None and 400 <= status < 500:
                cost = 0.0
            await budget.settle(self.max_cost_per_call, cost)
        meta["latency_s"] = latency
        meta["cost"] = cost if cost is not None else self.max_cost_per_call
        meta["cost_unknown"] = cost is None
        meta["usage"] = out.get("usage")
        meta["reasoning_tokens"] = out.get("reasoning_tokens")
        meta["stop_reason"] = out.get("stop_reason")
        await self.hub.journal.write({
            "at": time.time(), "model": self.model, "endpoint": self.provider, "attempt": 1, "status": status,
            "error": error, "cost": meta["cost"] if not meta["cost_unknown"] else None,
            "reserve": self.max_cost_per_call, "latency_s": latency, "tag": tag, "usage": out.get("usage"),
            "content": (out.get("content") or "")[:300],
        })
        if error:
            self.consecutive_failures += 1
            meta["error"] = error
            meta["provider_error"] = True
            return None, None, meta
        self.consecutive_failures = 0
        content = out.get("content") or ""
        if out.get("stop_reason") in ("refusal", "max_tokens", "incomplete"):
            meta["error"] = f"stop_reason {out.get('stop_reason')}"
            return None, None, meta
        label, equity = parse_answer(content, labels)
        if label is None:
            meta["error"] = f"unparseable answer: {content[:200]!r}"
        return label, equity, meta


class AnthropicClient(_DirectClient):
    """Claude com thinking adaptativo, effort explícito e saída em JSON estruturado; sem fallback de modelo
    (um fallback trocaria quem está jogando)."""

    provider = "anthropic"

    async def _call(self, system: str, user: str, labels: list[str]) -> dict[str, Any]:
        msg = await self.hub.anthropic.messages.create(
            model=self.model,
            max_tokens=self.max_tokens,
            system=system,
            thinking={"type": "adaptive"},
            output_config={"effort": self.effort, "format": {"type": "json_schema", "schema": _schema(labels)}},
            messages=[{"role": "user", "content": user}],
        )
        u = msg.usage
        cached = (getattr(u, "cache_read_input_tokens", 0) or 0)
        tin = (u.input_tokens or 0) + (getattr(u, "cache_creation_input_tokens", 0) or 0) + cached
        tout = u.output_tokens or 0
        text = next((b.text for b in msg.content if b.type == "text"), "")
        return {"content": text, "stop_reason": msg.stop_reason, "cost": self.cost(tin, cached, tout),
                "usage": {"input_tokens": tin, "output_tokens": tout, "cached_tokens": cached}}


class OpenAIClient(_DirectClient):
    """GPT pela Responses API, com reasoning effort explícito e JSON estruturado estrito."""

    provider = "openai"

    async def _call(self, system: str, user: str, labels: list[str]) -> dict[str, Any]:
        resp = await self.hub.openai.responses.create(
            model=self.model,
            instructions=system,
            input=user,
            reasoning={"effort": self.effort},
            max_output_tokens=self.max_tokens,
            text={"format": {"type": "json_schema", "name": "poker_action", "schema": _schema(labels), "strict": True}},
        )
        u = resp.usage
        cached = getattr(getattr(u, "input_tokens_details", None), "cached_tokens", 0) or 0
        reasoning = getattr(getattr(u, "output_tokens_details", None), "reasoning_tokens", None)
        tin, tout = u.input_tokens or 0, u.output_tokens or 0
        stop = "incomplete" if getattr(resp, "status", "") == "incomplete" else "end_turn"
        return {"content": resp.output_text or "", "stop_reason": stop, "cost": self.cost(tin, cached, tout),
                "usage": {"input_tokens": tin, "output_tokens": tout, "cached_tokens": cached},
                "reasoning_tokens": reasoning}


def dumps(x: Any) -> str:
    return json.dumps(x, ensure_ascii=False)
