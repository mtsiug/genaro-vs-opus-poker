"""O mata-mata de 4 inteiro num MP4 só (1080×1350, para o X) e num HTML para assistir e pausar.

Semifinal 1, semifinal 2 e a final, todas as mãos em ordem; antes de cada confronto o quadro do mata-mata
(~2 s) e, no fim, o campeão (~3,5 s). O ritmo é escalado para o vídeo inteiro ficar entre ~80 e 120 s.

Uso:
  python replay/bracket_video.py results/bracket-semi1 results/bracket-semi2 results/bracket-final \
      -o results/bracket-video.mp4 [--html results/bracket.html] [--target 105] [--no-video] \
      [--note "Champion on attempt 7 of 7 · same rules every attempt"]

--note escreve uma linha discreta no quadro do campeão (para declarar no próprio vídeo como o run foi escolhido).

Sem a pasta da final (ou sem hands.jsonl nela), sai o quadro até as semifinais, com a final "up next".
"""

from __future__ import annotations

import argparse
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import replay  # noqa: E402

ROOT = replay.HERE.parent  # experiments/poker-genaro


def main():
    ap = argparse.ArgumentParser(description="Vídeo e HTML do mata-mata.")
    ap.add_argument("dirs", nargs="+", type=Path, help="semifinal 1, semifinal 2 e (opcional) a final")
    ap.add_argument("-o", "--out", type=Path, default=ROOT / "results" / "bracket-video.mp4")
    ap.add_argument("--html", type=Path, help="padrão: bracket.html ao lado do MP4")
    ap.add_argument("--target", type=float, default=105.0, help="duração alvo em segundos (padrão 105)")
    ap.add_argument("--no-video", action="store_true", help="só o HTML")
    ap.add_argument("--note", help="uma linha discreta no quadro do campeão")
    args = ap.parse_args()

    dirs = [d if (d / "hands.jsonl").exists() else None for d in args.dirs]
    while len(dirs) < 3:
        dirs.append(None)
    if dirs[2] is None:
        print("a final ainda não tem mãos: o quadro termina nas semifinais", flush=True)
    html = replay.build_bracket(dirs, args.html or args.out.with_name("bracket.html"), note=args.note)
    print(html, flush=True)
    if not args.no_video:
        import video
        video.record(html, args.out, args.target, lo=.45, hi=1.0)


if __name__ == "__main__":
    main()
