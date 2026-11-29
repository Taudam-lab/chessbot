#!/bin/bash
# Script de demarrage de la VM Compute Engine (Container-Optimized OS) qui fait
# tourner lichess-bot. Il est relance a chaque boot et par
#   sudo google_metadata_script_runner startup
# pour deployer une nouvelle image (attribut de metadonnees "chessbot-image").
# Le token Lichess vient de Secret Manager (secret "lichess-bot-token") ; COS n'a
# pas gcloud, d'ou les appels REST avec le jeton du compte de service de la VM.
set -euo pipefail

MD=http://metadata.google.internal/computeMetadata/v1
md() { curl -sf -H "Metadata-Flavor: Google" "$MD/$1"; }

PROJECT=$(md project/project-id)
IMAGE=$(md instance/attributes/chessbot-image)
REGISTRY=${IMAGE%%/*}
ACCESS_TOKEN=$(md instance/service-accounts/default/token | sed -E 's/.*"access_token":"([^"]+)".*/\1/')

LICHESS_BOT_TOKEN=$(curl -sf -H "Authorization: Bearer $ACCESS_TOKEN" \
  "https://secretmanager.googleapis.com/v1/projects/$PROJECT/secrets/lichess-bot-token/versions/latest:access" \
  | grep -o '"data": *"[^"]*"' | sed -E 's/.*"([^"]*)"$/\1/' | base64 -d)
export LICHESS_BOT_TOKEN

# / est en lecture seule sur COS : config docker dans un dossier inscriptible.
export DOCKER_CONFIG=/var/lib/chessbot/docker
mkdir -p "$DOCKER_CONFIG"
echo "$ACCESS_TOKEN" | docker login -u oauth2accesstoken --password-stdin "https://$REGISTRY"

docker pull "$IMAGE"
docker rm -f lichess-bot 2>/dev/null || true
docker run -d --name lichess-bot --restart=always \
  -e LICHESS_BOT_TOKEN \
  --log-driver=gcplogs \
  "$IMAGE"
docker image prune -af --filter "until=1h" >/dev/null || true
