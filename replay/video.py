"""Grava o replay de um confronto como MP4 para postar no X (1080×1350, 4:5, 30 fps, H.264, sem áudio).

Usa o modo de vídeo do replay (?video: sem a marca e sem os controles, sempre claro) e grava quadro a quadro com o
Chromium do Playwright: as animações ficam paradas e são posicionadas no tempo exato de cada quadro, então o vídeo
sai liso mesmo se a máquina estiver ocupada. Só os quadros com animação são capturados; o resto é o último quadro
repetido (link no disco).

O ritmo vem do tipo de cada passo (BASE, em segundos) e é escalado para caber no tempo pedido; as animações da
página aceleram junto (?speed=).

Uso:
  python replay/video.py <run_dir> [--match a__vs__b] [--hands 0,1,5] [--top 6] [--out arquivo.mp4]
  (padrão: as 6 mãos de maior pote do confronto, |allin_adjusted|, na ordem em que foram jogadas)
"""

from __future__ import annotations

import argparse
import math
import os
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import replay  # noqa: E402

FPS = 30
# segundos por passo, antes da escala: o quadro do mata-mata e o campeão não escalam
BASE = {"bkt": 2.3, "champ": 3.6, "intro": 1.6, "end": 3.7,
        "deal": .8, "quiet": .45, "act": .66, "street": .75, "award": 1.75, "fold": .9}
FIXED = ("bkt", "champ", "intro", "end")


def plan(kinds: list[str], target: float, lo: float = .5, hi: float = 1.0) -> float:
    """O fator de escala dos passos das mãos para o total ficar perto de `target` segundos."""
    fixed = sum(BASE[k] for k in kinds if k in FIXED)
    var = sum(BASE[k] for k in kinds if k not in FIXED)
    if var <= 0:
        return 1.0
    return max(lo, min(hi, (target - fixed) / var))


def record(html: Path, out: Path, target: float = 100.0, lo: float = .5, hi: float = 1.0) -> Path:
    from playwright.sync_api import sync_playwright

    out = Path(out).resolve()
    out.parent.mkdir(parents=True, exist_ok=True)
    frames = Path(tempfile.mkdtemp(prefix="poker-video-"))
    n = 0

    def save(page):
        nonlocal n
        page.screenshot(path=str(frames / f"{n:06d}.png"))
        n += 1

    def hold(count):
        nonlocal n
        last = frames / f"{n - 1:06d}.png"
        for _ in range(max(0, count)):
            os.link(last, frames / f"{n:06d}.png")
            n += 1

    try:
        with sync_playwright() as pw:
            try:
                browser = pw.chromium.launch()
            except Exception:  # o Chromium do Playwright não está baixado: usa o Google Chrome da máquina
                browser = pw.chromium.launch(channel="chrome")
            page = browser.new_page(viewport={"width": 540, "height": 675}, device_scale_factor=2,
                                    color_scheme="light", reduced_motion="no-preference")
            page.goto(html.resolve().as_uri() + "?video")
            kinds = page.evaluate("window.__kinds")
            f = plan(kinds, target, lo, hi)
            speed = 1 / f if f < 1 else 1.0
            page.goto(html.resolve().as_uri() + f"?video&speed={speed:.3f}")
            page.evaluate("document.fonts.ready")
            total = sum(BASE[k] * (1 if k in FIXED else f) for k in kinds)
            print(f"{len(kinds)} passos, escala {f:.2f}, ~{total:.0f} s de vídeo", flush=True)

            for i, k in enumerate(kinds):
                page.evaluate(f"window.__step({i})")
                d = BASE[k] * (1 if k in FIXED else f)
                want = max(2, round(d * FPS))
                end = page.evaluate("window.__animEnd()")
                moving = min(want - 1, math.ceil(end / 1000 * FPS))
                for fr in range(moving):
                    page.evaluate(f"window.__seek({fr * 1000 / FPS})")
                    save(page)
                page.evaluate("window.__seek(99999)")  # fim de tudo: cartas no lugar, realce apagado
                save(page)
                hold(want - moving - 1)
                if i % 25 == 0:
                    print(f"  passo {i}/{len(kinds)}", flush=True)
            browser.close()

        subprocess.run([
            "ffmpeg", "-y", "-loglevel", "error", "-framerate", str(FPS), "-i", str(frames / "%06d.png"),
            "-c:v", "libx264", "-profile:v", "high", "-pix_fmt", "yuv420p", "-crf", "16", "-preset", "slow",
            "-r", str(FPS), "-movflags", "+faststart", str(out),
        ], check=True)
    finally:
        shutil.rmtree(frames, ignore_errors=True)
    print(f"{out} ({n} quadros, {n / FPS:.1f} s)")
    return out


def biggest(run_dir: Path, match_id: str | None, top: int) -> tuple[str, list[int]]:
    hands = replay.load_hands(Path(run_dir))
    match_id = match_id or hands[0]["match_id"]
    mh = [h for h in hands if h["match_id"] == match_id]
    pick = sorted(mh, key=lambda h: -abs(h["allin_adjusted"][0]))[:top]
    return match_id, sorted(h["hand_index"] for h in pick)


def main():
    ap = argparse.ArgumentParser(description="MP4 de um confronto heads-up.")
    ap.add_argument("run_dir", type=Path)
    ap.add_argument("--match")
    ap.add_argument("--hands", help="hand_index separados por vírgula (padrão: os maiores potes)")
    ap.add_argument("--top", type=int, default=6, help="quantas mãos de maior pote (padrão 6)")
    ap.add_argument("--target", type=float, default=100.0, help="duração alvo em segundos (padrão 100)")
    ap.add_argument("--out", type=Path)
    args = ap.parse_args()

    if args.hands:
        match_id = args.match
        hands = [int(x) for x in args.hands.split(",") if x.strip()]
    else:
        match_id, hands = biggest(args.run_dir, args.match, args.top)
    run = Path(args.run_dir).resolve()
    stem = f"{run.name}__{match_id or 'match'}"
    html = replay.build(run, match_id, replay.HERE / "out" / f"{stem}__video.html", hands)
    record(html, args.out or replay.HERE / "out" / f"{stem}.mp4", args.target)


if __name__ == "__main__":
    main()
