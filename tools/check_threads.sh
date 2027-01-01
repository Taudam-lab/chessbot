#!/bin/bash
# Dialogue UCI complet avec plusieurs threads (environ 25 s) : positions, ponder, stop,
# pendule courte, changements de Threads et de Hash en cours de route.
#
#   tools/check_threads.sh MOTEUR [THREADS] [RESEAU]
#
# RESEAU vide : celui integre a l'executable. Code 1 si le moteur ne repond pas a tout.
engine=$1 threads=${2:-2} net=${3:-}
work=$(mktemp -d)
(
  echo uci; echo "setoption name Hash value 64"; echo "setoption name Threads value $threads"
  [[ -n $net ]] && echo "setoption name EvalFile value $net"
  echo isready; sleep 1
  for position in "startpos" "startpos moves e2e4 e7e5 g1f3" \
      "fen r1b2rk1/2q1bppp/p2p1n2/np2p3/3PP3/5N1P/PPBN1PP1/R1BQR1K1 b - - 0 13" \
      "fen 8/5pk1/3r2p1/p6p/P1R4P/6P1/5PK1/8 w - - 0 40" "fen 6k1/5ppp/8/8/8/8/5PPP/3R2K1 w - - 0 1"; do
    echo "position $position"; echo "go movetime 2000"; sleep 2.6
  done
  echo ucinewgame; echo "position startpos moves e2e4"
  echo "go ponder wtime 20000 btime 20000 winc 100 binc 100"; sleep 1.5; echo ponderhit; sleep 4
  echo "go infinite"; sleep 1; echo stop; sleep 0.3
  echo "go ponder wtime 9000 btime 9000"; sleep 0.5; echo stop; sleep 0.3
  echo "setoption name Threads value 3"; echo "go wtime 1000 btime 1000"; sleep 1.5
  echo "setoption name Hash value 32"; echo "go movetime 500"; sleep 1
  echo "go infinite"; sleep 0.3; echo quit
) | $engine 2> "$work/err" | tr -d '\r' > "$work/out"
code=${PIPESTATUS[1]}
moves=$(grep -c '^bestmove [a-h]' "$work/out")
grep -E "^id name|name Threads" "$work/out"
grep "reseau" "$work/err" | sort | uniq -c
grep "movetime 2.00s" "$work/err" | cut -c1-180
echo "code $code, $moves coups sur 11, mat en 1 : $(grep -c 'bestmove d1d8' "$work/out")"
[[ $code -eq 0 && $moves -eq 11 ]]
