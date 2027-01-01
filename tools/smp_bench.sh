#!/bin/bash
# Vitesse du moteur en cours de test avec 1, 2, 4 et 8 threads, un thread par coeur physique.
# Lance par tools/gcp_arena.sh --setup, avant les parties (environ 50 s).
NET=lichess-bot-service/net234l-512-s8-tri.bin
CORES=$(lscpu -p=CPU,CORE | grep -v '^#' | sort -t, -k2,2n -u | cut -d, -f1 | head -8 | paste -sd,)
for t in 1 2 4 8; do
  ( echo "setoption name Hash value 256"; echo "setoption name EvalFile value $NET"; echo "setoption name Threads value $t"
    for fen in "r1bqkb1r/pp1n1ppp/2p1pn2/3p4/2PP4/2N1PN2/PP3PPP/R1BQKB1R w KQkq - 0 6" "r2q1rk1/pp2bppp/2n1pn2/3p4/3P4/2NBPN2/PP3PPP/R2Q1RK1 w - - 0 10" \
               "r1b2rk1/2q1bppp/p2p1n2/np2p3/3PP3/5N1P/PPBN1PP1/R1BQR1K1 b - - 0 13" "2r3k1/pp3pp1/4p2p/3q4/3P4/P4Q1P/1P3PP1/2R3K1 w - - 0 25"; do
      echo ucinewgame; echo "position fen $fen"; echo "go infinite"; sleep 3; echo stop; sleep 0.1
    done; echo quit ) | taskset -c "$CORES" engine/build-dev/taudambot 2>&1 >/dev/null |
    awk -v t="$t" '/n\/s/ { for (i = 1; i <= NF; ++i) { if ($i ~ /^n\/s/) s += $(i-1); if ($i == "profondeur") d += $(i+1) } ++n }
                   END { printf "vitesse %d thread(s) : %.0f n/s, profondeur moyenne %.1f\n", t, s / n, d / n }' | tee -a ~/vitesse.txt
done
