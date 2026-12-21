"""Plusieurs matchs de l'arene a la suite, sur une meme machine.

Les arguments de chaque match sont ceux de `tools.arena`, separes par `::`.
`--workers N` (donne par `tools/gcp_arena.sh`) vaut pour tous. Les matchs
s'enchainent dans le meme journal ; un match qui echoue n'arrete pas les
suivants.

Usage (depuis la racine du projet) :
    python -m tools.arena_queue --workers 6 --bot-a cpp-dev --bot-b cpp --option-a X=1 --sprt 0,10 \\
        :: --bot-a cpp-dev --bot-b cpp --option-a Y=1 --sprt 0,10
"""

from __future__ import annotations

import subprocess
import sys


def split_matches(argv: list[str]) -> tuple[list[str], list[list[str]]]:
    """Separe `--workers N` (commun) des arguments propres a chaque match."""
    common: list[str] = []
    matches: list[list[str]] = [[]]
    i = 0
    while i < len(argv):
        if argv[i] == "--workers" and i + 1 < len(argv):
            common += argv[i : i + 2]
            i += 2
            continue
        if argv[i] == "::":
            matches.append([])
        else:
            matches[-1].append(argv[i])
        i += 1
    return common, [m for m in matches if m]


def main() -> None:
    common, matches = split_matches(sys.argv[1:])
    if not matches:
        raise SystemExit(__doc__)
    failures = 0
    for k, args in enumerate(matches, 1):
        print(f"=== Match {k}/{len(matches)} : {' '.join(args)}", flush=True)
        code = subprocess.call([sys.executable, "-u", "-m", "tools.arena", *common, *args])
        if code:
            failures += 1
            print(f"=== Match {k} : code de sortie {code}", flush=True)
        print(flush=True)
    sys.exit(1 if failures else 0)


if __name__ == "__main__":
    main()
