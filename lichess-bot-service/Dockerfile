# Etape 1 : compilation du moteur C++ (engine/) en 64 bits.
#
# -march=x86-64-v3 : AVX2, FMA, BMI2 en plus de POPCNT et SSE4.2. Le calcul du
# reseau NNUE est vectorise par le compilateur, en 256 bits au lieu de 128.
# Toutes les machines GCP actuelles (dont la t2d du bot, AMD Milan) l'ont ;
# sans AVX2, le moteur s'arreterait des le lancement (instruction illegale).
# Pas -march=native : il dependrait du processeur de la machine de build.
# libstdc++ et libgcc sont liees en statique ; la glibc reste dynamique. On
# compile sous bookworm alors que python:3.11-slim est en trixie : c'est le
# bon sens, un programme lie a une glibc ancienne tourne sur une plus recente.
FROM debian:bookworm-slim AS engine
RUN apt-get update \
    && apt-get install -y --no-install-recommends g++ make \
    && rm -rf /var/lib/apt/lists/*
# -flto=auto et `make pgo` (compilation guidee par le profil de `taudambot bench`
# avec le reseau de production) : meme recherche, +16 % de n/s sur la t2d du bot
# avec les grandes pages de la table (21/12/2026, docs/decisions/).
COPY engine/ /engine/
COPY lichess-bot-service/net234m-512-s8-tri.bin /engine/net.bin
RUN make -C /engine clean \
    && make -C /engine pgo PGO_NET=/engine/net.bin \
        CXXFLAGS="-O3 -std=c++14 -march=x86-64-v3 -flto=auto -Wall -Wextra" \
        LDFLAGS="-static-libstdc++ -static-libgcc" \
    && make -C /engine build/perft \
        CXXFLAGS="-O3 -std=c++14 -march=x86-64-v3 -Wall -Wextra" \
        LDFLAGS="-static-libstdc++ -static-libgcc" \
    # Le build echoue si la generation des coups est fausse sur cette plateforme.
    && /engine/build/perft suite 4

# Etape 2 : lichess-bot, qui lance le moteur et parle a Lichess.
FROM python:3.11-slim

# lichess-bot n'est pas un paquet pip : on clone le repo officiel a un
# commit fixe pour que le build reste reproductible. Les tags type "1.1.3"
# sont un ancien schema de versions (deps python-chess/PyYAML obsoletes) ;
# le projet est desormais versionne en CalVer via des commits automatiques
# sur master, d'ou l'epingle sur un SHA plutot qu'un tag.
ARG LICHESS_BOT_REF=df7e730de58cc3ef2f1415a0dc2eeda842d39167

RUN apt-get update \
    && apt-get install -y --no-install-recommends git \
    && rm -rf /var/lib/apt/lists/*

WORKDIR /lichess-bot
RUN git init -q . \
    && git fetch -q --depth 1 https://github.com/lichess-bot-devs/lichess-bot.git ${LICHESS_BOT_REF} \
    && git checkout -q FETCH_HEAD \
    && rm -rf .git
RUN pip install --no-cache-dir -r requirements.txt

# Le moteur UCI (voir engine/src/uci_main.cpp), dans engine.dir de config.yml.
COPY --from=engine /engine/build/taudambot /lichess-bot/engines/taudambot

COPY lichess-bot-service/config.yml /lichess-bot/config.yml
COPY lichess-bot-service/book.bin /lichess-bot/engines/book.bin
# Reseau NNUE (data/nnue/net234m-512-s8-tri.bin, 768 -> 512x2 -> 16 -> 32 -> 1 par tranche de pieces, donnees gen 2 + gen 3 + gen 4, net234l prolonge de 4 epoques,
# neurones ranges par tools/sort_neurons.py, cf. VERSIONS.md), charge par l'option UCI
# EvalFile de config.yml.
COPY lichess-bot-service/net234m-512-s8-tri.bin /lichess-bot/engines/net234m-512-s8-tri.bin

CMD ["python3", "lichess-bot.py"]
