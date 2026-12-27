#!/bin/bash
# Compile les executables a publier (release GitHub, testeurs du CCRL) : 64 bits,
# reseau integre, sans aucune bibliotheque a installer.
#
#   tools/build_release.sh linux|windows VERSION DOSSIER
#
# A lancer a la racine du depot, dans une Debian 12 (voir tools/release.yaml) avec
# g++ et make, plus g++-mingw-w64-x86-64, binutils-mingw-w64-x86-64 et wine64 pour Windows.
#
# Deux variantes par systeme :
#   avx2      processeurs a partir de 2013 (Intel Haswell) / 2015 (AMD) : x86-64-v3 ;
#   sse42     processeurs plus anciens, a partir de 2009 : x86-64-v2, plus lent.
# Compilation en deux passes guidees par le profil de `bench`, comme en production.
set -euo pipefail
TARGET=$1 VERSION=$2 OUT=$3
NET=lichess-bot-service/net234l-512-s8-tri.bin
SOURCES="bitboard position movegen nnue eval search uci_main"
mkdir -p "$OUT"

if [[ $TARGET == windows ]]; then
  CXX=x86_64-w64-mingw32-g++ STRIP=x86_64-w64-mingw32-strip EXE=.exe RUN=wine
  export WINEDEBUG=-all
  # Sous Windows 64 bits, g++ n'aligne pas toujours la pile sur 32 octets alors que
  # le code AVX le suppose (bug 54412 de GCC) : on demande des acces non alignes.
  # Pile de 8 Mo pour tous les threads, comme sous Linux (2 Mo par defaut).
  EXTRA="-Wa,-muse-unaligned-vector-move -Wl,--stack,8388608"
else
  CXX=g++ STRIP=strip EXE= RUN= EXTRA=
fi

build() {
  local variant=$1 arch=$2 dir=build-release/$TARGET-$1
  local exe=$dir/taudambot$EXE
  mkdir -p "$dir"
  local flags="-O3 -std=c++14 -march=$arch -flto=auto -Wall -Wextra -DEMBEDDED_NET -DENGINE_VERSION=$VERSION $EXTRA"
  local files=() name
  for name in $SOURCES; do files+=("engine/src/$name.cpp"); done
  $CXX -c -DEMBED_NET_FILE=\"$NET\" -o "$dir/net.o" engine/src/embedded_net.S
  $CXX $flags -fprofile-generate -o "$exe" "${files[@]}" "$dir/net.o" -static
  $RUN "$exe" bench 13 > /dev/null
  $CXX $flags -fprofile-use -fprofile-correction -o "$exe" "${files[@]}" "$dir/net.o" -static
  $STRIP "$exe"
  cp "$exe" "$OUT/taudambot-$VERSION-$TARGET-x64-$variant$EXE"
  echo "$TARGET $variant : $(ls "$dir"/*.gcda | wc -l) profils, $(stat -c %s "$exe") octets, $($RUN "$exe" bench 13 | tail -1 | tr -d '\r')"
}

build avx2 x86-64-v3 & first=$!
build sse42 x86-64-v2 & second=$!
wait $first
wait $second
