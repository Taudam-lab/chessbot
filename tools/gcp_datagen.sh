#!/bin/bash
# Genere des donnees d'entrainement NNUE (engine/build/datagen : le moteur joue
# contre lui-meme) sur une VM Spot ephemere de GCP, puis la supprime.
#
# Ce qui est envoye sur la VM : engine/ de l'arbre de travail (modifications
# non commitees comprises). Un processus datagen par vCPU, chacun avec sa graine.
# Chaque processus ecrit des tranches de --chunk-minutes, compressees en zstd
# des qu'elles sont finies et rapatriees au fil de l'eau dans
# data/datagen/<nom de la VM>/ : si Google reprend la VM, seules les tranches
# en cours sont perdues.
#
# Format des lignes (une position par ligne, cf. engine/src/datagen_main.cpp) :
#   <FEN> | <score des Blancs en cp> | <resultat des Blancs : 1.0 / 0.5 / 0.0>
#
# Quota du projet : 64 vCPU toutes regions confondues, dont 1 pour la VM du bot.
#
# Garde-fous de cout : la VM est supprimee a la fin du script (meme sur erreur
# ou Ctrl+C), et GCP la supprime de toute facon apres --hours + 1 h.
#
# Portable eteint : avec --detach (et --bucket), le script rend la main des que
# des positions sont ecrites (ou apres 8 min) et ne supprime plus la VM, que sa
# propre fermeture supprimerait sinon. GCP la supprime apres --hours + 1 h.
#
# Usage (Git Bash, depuis n'importe ou dans le depot) :
#   tools/gcp_datagen.sh [options] [-- <arguments de datagen>]
#   tools/gcp_datagen.sh --hours 4 -- --nodes 5000
#
# Options :
#   --machine TYPE        type de VM (defaut : c2d-highcpu-16, 16 vCPU, ~0,10 $/h en Spot)
#   --zone ZONE           (defaut : europe-west1-b)
#   --hours H             duree de generation (defaut : 4)
#   --chunk-minutes M     duree d'une tranche (defaut : 30)
#   --seed-base N         graine de depart (defaut : tiree de la date, pour ne
#                         jamais regenerer les memes parties d'un lancement a l'autre)
#   --with FICHIER        fichier du depot a envoyer en plus de engine/ (repetable), au
#                         meme chemin relatif : ex. --with data/nnue/net1.bin puis
#                         -- --net data/nnue/net1.bin
#   --bucket gs://B/P     depose aussi chaque tranche finie dans ce bucket GCS, depuis
#                         la VM : les donnees ne dependent plus du portable (veille).
#                         Le journal de datagen de chaque tranche (.log) y va aussi.
#                         Demande --service-account, avec le droit d'ecrire dans B.
#   --service-account SA  compte de service de la VM (sinon : aucun)
#   --no-fetch            ne pas rapatrier les tranches sur le portable (avec --bucket)
#   --keep                ne pas supprimer la VM a la fin (pour deboguer)
#   --detach              rendre la main une fois la generation lancee (demande --bucket)
#   --dry-run             preparer le paquet et afficher le script distant, sans creer de VM
#   -y, --yes             ne pas demander de confirmation
set -euo pipefail

PROJECT=taudambot-chess
ZONE=europe-west1-b
MACHINE=c2d-highcpu-16
HOURS=4
CHUNK_MINUTES=30
SEED_BASE=$(date +%s)00000
KEEP=0
DETACH=0
YES=0
DRY_RUN=0
POLL_SECONDS=300
WITH=()
BUCKET=
SERVICE_ACCOUNT=
FETCH=1

usage() { sed -n '2,/^set -euo/p' "$0" | sed '$d; s/^# \{0,1\}//'; }

while [[ $# -gt 0 ]]; do
  case $1 in
    --machine) MACHINE=$2; shift 2 ;;
    --zone) ZONE=$2; shift 2 ;;
    --hours) HOURS=$2; shift 2 ;;
    --chunk-minutes) CHUNK_MINUTES=$2; shift 2 ;;
    --seed-base) SEED_BASE=$2; shift 2 ;;
    --with) WITH+=("$2"); shift 2 ;;
    --bucket) BUCKET=${2%/}; shift 2 ;;
    --service-account) SERVICE_ACCOUNT=$2; shift 2 ;;
    --no-fetch) FETCH=0; shift ;;
    --keep) KEEP=1; shift ;;
    --detach) DETACH=1; FETCH=0; shift ;;
    --dry-run) DRY_RUN=1; shift ;;
    -y|--yes) YES=1; shift ;;
    -h|--help) usage; exit 0 ;;
    --) shift; break ;;
    *) echo "Option inconnue : $1 (les arguments de datagen vont apres --)" >&2; exit 2 ;;
  esac
done
DATAGEN_ARGS=("$@")
[[ $HOURS =~ ^[0-9]+$ && $HOURS -ge 1 ]] || { echo "--hours : nombre entier d'heures attendu" >&2; exit 2; }
[[ -z $BUCKET || ( $BUCKET == gs://* && -n $SERVICE_ACCOUNT ) ]] \
  || { echo "--bucket : gs://BUCKET[/PREFIXE] attendu, avec --service-account" >&2; exit 2; }
[[ $FETCH -eq 1 || -n $BUCKET ]] || { echo "--no-fetch ou --detach sans --bucket : les donnees seraient perdues" >&2; exit 2; }

ROOT=$(git rev-parse --show-toplevel)
cd "$ROOT"

NAME=datagen-$(date +%Y%m%d-%H%M%S)
OUT_LOCAL=data/datagen/$NAME
WORK=$(mktemp -d)
MAX_RUN=$((HOURS + 1))h

gc() { gcloud --project "$PROJECT" --quiet "$@"; }
vm_ssh() { gc compute ssh "$NAME" --zone "$ZONE" --strict-host-key-checking=no --command "$1"; }

# Rapatrie les tranches finies qui ne sont pas encore en local. gcloud est un
# programme Windows : chemins relatifs, depuis le dossier de destination.
# Un fichier par appel : sous Windows, gcloud compute scp avec plusieurs
# sources distantes echoue sans rien copier. Copie dans un .part puis
# renommage, pour qu'une copie interrompue ne passe pas pour une tranche complete.
fetch_chunks() {
  [[ $FETCH -eq 1 ]] || return 0
  local remote failed=0
  remote=$(vm_ssh 'ls chunks 2>/dev/null | grep "\.zst$" | tr "\n" " "' 2>/dev/null | tr -d '\r') || return 0
  for f in $remote; do
    [[ -f $OUT_LOCAL/$f ]] && continue
    if (cd "$OUT_LOCAL" && gc compute scp --zone "$ZONE" --strict-host-key-checking=no \
          "$NAME:chunks/$f" "$f.part" >/dev/null 2>&1); then
      mv "$OUT_LOCAL/$f.part" "$OUT_LOCAL/$f"
    else
      rm -f "$OUT_LOCAL/$f.part"
      failed=$((failed + 1))
    fi
  done
  [[ $failed -eq 0 ]] || echo "  ($failed tranches non rapatriees, nouvel essai au prochain point)" >&2
}

# --- 1. Paquet : engine/ de l'arbre de travail, plus les fichiers --with.
git ls-files -z --cached --others --exclude-standard -- engine/ > "$WORK/files"
for f in ${WITH[@]+"${WITH[@]}"}; do
  [[ -f $f ]] || { echo "--with : $f introuvable (chemin relatif a la racine du depot)" >&2; exit 2; }
  printf '%s\0' "$f" >> "$WORK/files"
done
tar -czf "$WORK/engine.tgz" --null -T "$WORK/files"

QUOTED_ARGS=
[[ ${#DATAGEN_ARGS[@]} -gt 0 ]] && QUOTED_ARGS=$(printf ' %q' "${DATAGEN_ARGS[@]}")
cat > "$WORK/run.sh" <<EOF
#!/bin/bash
set -euo pipefail
cd ~
exec > >(tee -a setup.log) 2>&1
trap 'code=\$?; [[ -f ~/datagen.exit ]] || echo "installation:\$code" > ~/datagen.exit' EXIT
APT='sudo DEBIAN_FRONTEND=noninteractive apt-get -o DPkg::Lock::Timeout=300 -qq'
\$APT update
\$APT install -y g++ make zstd >/dev/null
rm -rf engine && tar -xzf engine.tgz
make -C engine build/datagen build/perft CXXFLAGS='-O3 -std=c++14 -march=native -Wall -Wextra'
engine/build/perft suite 4
mkdir -p chunks
WORKERS=\$(nproc)
END=\$(( \$(date +%s) + $HOURS * 3600 ))
echo "datagen compile, \$WORKERS processus jusqu'a \$(TZ=Europe/Paris date -d @\$END +%H:%M) (heure de Paris)"
# Depot dans GCS par l'API JSON, avec le jeton du compte de service de la VM :
# rien a installer. Le nom de la VM prefixe les tranches (plusieurs VM en parallele).
upload() {
  local token bucket=\${BUCKET_PATH%%/*} prefix=\${BUCKET_PATH#*/}
  [[ \$prefix == "\$BUCKET_PATH" ]] && prefix=
  token=\$(curl -sf -H 'Metadata-Flavor: Google' \
    http://metadata.google.internal/computeMetadata/v1/instance/service-accounts/default/token \
    | sed -E 's/.*"access_token":"([^"]+)".*/\1/')
  curl -sf --retry 5 -X POST --data-binary @"\$1" -H "Authorization: Bearer \$token" \
    -H 'Content-Type: application/zstd' \
    "https://storage.googleapis.com/upload/storage/v1/b/\$bucket/o?uploadType=media&name=\${prefix:+\$prefix/}$NAME/\$(basename "\$1")" > /dev/null
}
BUCKET_PATH=${BUCKET#gs://}
worker() {
  local i=\$1 k=0 left minutes file
  while true; do
    left=\$(( (END - \$(date +%s)) / 60 ))
    (( left >= 1 )) || break
    minutes=\$(( left < $CHUNK_MINUTES ? left : $CHUNK_MINUTES ))
    file=chunks/w\${i}_c\${k}.txt
    engine/build/datagen --out "\$file" --minutes "\$minutes" --seed \$(( $SEED_BASE + i * 1000 + k ))$QUOTED_ARGS 2> "\${file%.txt}.log"
    wc -l < "\$file" >> chunks/counts
    zstd -q --rm "\$file"
    if [[ -n "$BUCKET" ]]; then
      upload "\$file.zst" || echo "envoi de \$file.zst vers $BUCKET echoue" >> chunks/upload.log
      # Journal de la tranche (parties gardees, jetees, resultats).
      upload "\${file%.txt}.log" || echo "envoi du journal de \$file echoue" >> chunks/upload.log
    fi
    k=\$((k + 1))
  done
}
# wait sur les seuls processus de generation : un wait sans argument attendrait
# aussi le tee du journal (substitution de processus), qui ne finit jamais.
PIDS=()
for i in \$(seq 0 \$((WORKERS - 1))); do worker \$i & PIDS+=(\$!); done
wait "\${PIDS[@]}"
echo 0 > ~/datagen.exit
EOF

echo "VM Spot $NAME : $MACHINE, zone $ZONE, projet $PROJECT, $HOURS h de generation (supprimee au plus tard apres $MAX_RUN)"
echo "Paquet : $(tr -cd '\0' < "$WORK/files" | wc -c) fichiers de engine/, graines a partir de $SEED_BASE"
echo "datagen :${QUOTED_ARGS:- (options par defaut)}"
[[ ${#WITH[@]} -eq 0 ]] || echo "Fichiers en plus : ${WITH[*]}"
echo "Donnees :$([[ $FETCH -eq 1 ]] && echo " $OUT_LOCAL/")${BUCKET:+ $BUCKET/$NAME/}"
if [[ $DRY_RUN -eq 1 ]]; then
  echo "--- script distant (run.sh) ---"
  cat "$WORK/run.sh"
  rm -rf "$WORK"
  exit 0
fi
if [[ $YES -eq 0 ]]; then
  read -r -p "Creer la VM (facturee tant qu'elle existe) ? [o/N] " answer
  [[ $answer == [oOyY]* ]] || { echo "Abandon."; exit 1; }
fi
mkdir -p "$OUT_LOCAL"

# --- 2. VM. La suppression est garantie par le trap, et par GCP apres MAX_RUN.
cleanup() {
  status=$?
  if [[ -n ${CREATED:-} && -n ${DETACHED:-} ]]; then
    echo "VM $NAME laissee en marche : tranches dans $BUCKET/$NAME/, suppression par GCP apres $MAX_RUN"
  elif [[ -n ${CREATED:-} ]]; then
    fetch_chunks
    if [[ $KEEP -eq 1 ]]; then
      echo "VM conservee (--keep) : gcloud compute instances delete $NAME --zone $ZONE --project $PROJECT"
    else
      echo "Suppression de la VM $NAME..."
      gc compute instances delete "$NAME" --zone "$ZONE" >/dev/null 2>&1 \
        || echo "ATTENTION : suppression echouee, la supprimer a la main (gcloud compute instances delete $NAME --zone $ZONE --project $PROJECT)" >&2
    fi
  fi
  rm -rf "$WORK"
  exit "$status"
}
trap cleanup EXIT
trap 'exit 130' INT TERM

if [[ -n $SERVICE_ACCOUNT ]]; then
  ACCOUNT_FLAGS="--service-account=$SERVICE_ACCOUNT --scopes=storage-rw"
else
  ACCOUNT_FLAGS="--no-service-account --no-scopes"
fi
gc compute instances create "$NAME" --zone "$ZONE" --machine-type "$MACHINE" \
  --provisioning-model=SPOT --instance-termination-action=DELETE --max-run-duration="$MAX_RUN" \
  --image-family=debian-12 --image-project=debian-cloud --boot-disk-size=20GB \
  $ACCOUNT_FLAGS --labels=purpose=datagen >/dev/null
CREATED=1
echo "VM creee, attente de SSH..."
for attempt in $(seq 1 20); do
  vm_ssh true >/dev/null 2>&1 && break
  [[ $attempt -eq 20 ]] && { echo "SSH injoignable sur $NAME" >&2; exit 1; }
  sleep 10
done

# --- 3. Envoi et lancement en arriere-plan (survit a une coupure SSH).
(cd "$WORK" && gc compute scp --zone "$ZONE" --strict-host-key-checking=no engine.tgz run.sh "$NAME:." >/dev/null)
vm_ssh "setsid nohup bash run.sh > /dev/null 2>&1 < /dev/null &"
echo "Generation lancee. Point toutes les $((POLL_SECONDS / 60)) min."

# --- 4. Suivi : une ligne "statut|positions des tranches finies|positions en cours|tranches|derniere ligne".
[[ $DETACH -eq 1 ]] && POLL_SECONDS=60
STARTED=$SECONDS
while true; do
  sleep "$POLL_SECONDS"
  # Seul un "was not found" prouve que la VM n'existe plus (cf. gcp_arena.sh).
  if ! described=$(gc compute instances describe "$NAME" --zone "$ZONE" --format="value(status)" 2>&1); then
    if [[ $described != *"was not found"* ]]; then
      echo "$(date +%H:%M) : GCP injoignable, nouvel essai dans $((POLL_SECONDS / 60)) min"
      continue
    fi
    echo "La VM a disparu (reprise par Google ou duree maximale atteinte). Tranches rapatriees : $OUT_LOCAL/" >&2
    CREATED=
    exit 1
  fi
  state=$(vm_ssh 'echo "$(cat datagen.exit 2>/dev/null || echo running)|$(awk "{s+=\$1} END {print s+0}" chunks/counts 2>/dev/null)|$(cat chunks/*.txt 2>/dev/null | wc -l)|$(ls chunks 2>/dev/null | grep -c "\.zst$")|$(tail -1 setup.log 2>/dev/null | tr -d "|")"' 2>/dev/null \
    | tr -d '\r\n' || true)
  [[ -n $state ]] || state="ssh ?||||"
  IFS='|' read -r status done_pos running_pos chunks last <<<"$state"
  fetch_chunks
  echo "$(date +%H:%M) : ${done_pos:-?} positions dans ${chunks:-?} tranches finies, ${running_pos:-?} en cours${last:+ ($last)}"
  if [[ $DETACH -eq 1 && $status == running ]] && { [[ $running_pos =~ ^[0-9]+$ && $running_pos -gt 0 ]] || (( SECONDS - STARTED > 480 )); }; then
    DETACHED=1
    exit 0
  fi
  if [[ $status != running && $status != "ssh ?" ]]; then
    if [[ $status != 0 ]]; then
      echo "La generation s'est terminee en erreur ($status). Voir setup.log sur la VM (--keep pour la garder)." >&2
      vm_ssh 'tail -30 setup.log' 2>/dev/null || true
      exit 1
    fi
    echo "Termine : $(ls "$OUT_LOCAL" | grep -c '\.zst$') tranches dans $OUT_LOCAL/"
    exit 0
  fi
done
