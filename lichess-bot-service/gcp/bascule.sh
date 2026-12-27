#!/bin/bash
# A lancer en root sur la VM du bot : precharge l'image de la metadonnee
# chessbot-image, attend que le bot soit entre deux parties, puis relance le
# conteneur (script de demarrage de la VM).
#
#   sudo setsid nohup bash ~/bascule.sh > ~/bascule-vN.log 2>&1 < /dev/null &
#   sudo bash ~/bascule.sh --verifier    # dit si le bot est libre, sans rien changer
#
# « Libre » = la liste des parties en cours du compte (api/account/playing, avec
# le jeton du bot) est vide, trois fois de suite. Toute autre reponse (erreur,
# coupure, format inattendu) compte comme occupe. Ne pas revenir a
# api/users/status : le 26/12/2026, il n'indiquait pas une partie en cours, et le
# bot a ete relance au milieu.
MD=http://metadata.google.internal/computeMetadata/v1
md() { curl -sf -H "Metadata-Flavor: Google" "$MD/$1"; }

LICHESS_TOKEN=$(docker inspect -f '{{range .Config.Env}}{{println .}}{{end}}' lichess-bot | sed -n 's/^LICHESS_BOT_TOKEN=//p')
[[ -n $LICHESS_TOKEN ]] || { echo "jeton Lichess introuvable (conteneur lichess-bot absent ?), rien n'est change"; exit 1; }

# Le jeton passe par l'entree standard, pour ne pas apparaitre dans la liste des processus.
parties() { printf 'Authorization: Bearer %s' "$LICHESS_TOKEN" | curl -sf --max-time 10 -H @- https://lichess.org/api/account/playing; }
# Reponse quand il ne joue pas : {"nowPlaying":[],"nbMyTurn":0}
une_fois_libre() { [[ $(parties | tr -d '[:space:]') == '{"nowPlaying":[]'[,}]* ]]; }
libre() { une_fois_libre && sleep 2 && une_fois_libre && sleep 2 && une_fois_libre; }

if [[ ${1:-} == --verifier ]]; then
  if libre; then echo "libre"; else echo "occupe : $(parties | grep -o '"gameId":"[^"]*"' | tr '\n' ' ')"; fi
  exit 0
fi

IMAGE=$(md instance/attributes/chessbot-image)
echo "$(date -u +%FT%TZ) image visee : $IMAGE"
TOKEN=$(md instance/service-accounts/default/token | sed -E 's/.*"access_token":"([^"]+)".*/\1/')
export DOCKER_CONFIG=/var/lib/chessbot/docker
echo "$TOKEN" | docker login -u oauth2accesstoken --password-stdin "https://${IMAGE%%/*}" >/dev/null && docker pull -q "$IMAGE" \
  || { echo "$(date -u +%FT%TZ) image non telechargee, rien n'est change"; exit 1; }

end=$((SECONDS + 12 * 3600))
while (( SECONDS < end )); do
  if libre; then
    echo "$(date -u +%FT%TZ) bot libre, bascule"
    google_metadata_script_runner startup
    echo "$(date -u +%FT%TZ) redemarrage fini (code $?)"
    docker ps --format '{{.Image}} {{.Status}}'
    exit 0
  fi
  sleep 5
done
echo "$(date -u +%FT%TZ) abandon : jamais libre en 12 h"
exit 1
