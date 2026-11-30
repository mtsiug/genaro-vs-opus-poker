"""Um confronto 1v1 inteiro num MP4 (1080×1350, para o X) e num HTML para assistir e pausar.

Todas as mãos em ordem e o cartão do vencedor com o placar final (~3,7 s); --intro põe antes o cartão de
abertura com os dois jogadores (~1,6 s). --note escreve uma linha discreta no cartão do vencedor (p. ex. como o run foi escolhido).

Uso:
  python replay/duel_video.py results/attempts/02/semi1 -o results/genaro-vs-opus.mp4 \\
      [--html results/genaro-vs-opus.html] [--note "..."] [--target 60] [--no-video]
"""

from __future__ import annotations

import argparse
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import replay  # noqa: E402


def main():
    ap = argparse.ArgumentParser(description="Vídeo e HTML de um confronto 1v1.")
    ap.add_argument("run_dir", type=Path)
    ap.add_argument("-o", "--out", type=Path, required=True, help="o MP4")
    ap.add_argument("--html", type=Path, help="padrão: o mesmo nome do MP4, em .html")
    ap.add_argument("--match", help="a__vs__b (padrão: o primeiro do arquivo)")
    ap.add_argument("--note", help="uma linha discreta no cartão do vencedor")
    ap.add_argument("--target", type=float, default=60.0, help="duração alvo em segundos (padrão 60)")
    ap.add_argument("--no-video", action="store_true", help="só o HTML")
    ap.add_argument("--intro", action="store_true", help="cartão de abertura com os dois jogadores")
    args = ap.parse_args()

    html = replay.build_duel(args.run_dir, args.html or args.out.with_suffix(".html"), note=args.note,
                             match_id=args.match, intro=args.intro)
    print(html, flush=True)
    if not args.no_video:
        import video
        # mãos curtas: o ritmo pode desacelerar até 1,8× para o vídeo ficar legível e perto do alvo
        video.record(html, args.out, args.target, lo=.5, hi=1.8)


if __name__ == "__main__":
    main()
