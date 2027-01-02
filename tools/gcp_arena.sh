#!/bin/bash
# Joue un match de l'arene (tools/arena.py) sur une VM Spot ephemere de GCP, puis
# la supprime. Le portable reste libre et le match va plus vite (8 coeurs
# physiques sur la machine par defaut contre 4 en local).
#
# Ce qui est envoye sur la VM : l'arbre de travail tel quel (fichiers suivis et
# non suivis hors .gitignore, modifications non commitees comprises), plus les
# fichiers passes en argument a l'arene (ex. un livre ou une evaluation de data/,
# chemin relatif a la racine du depot).
#
# Les deux moteurs C++ :
#   cpp     = engine/ tel qu'il est au commit --ref (HEAD par defaut), la reference ;
#   cpp-dev = engine/ de l'arbre de travail, la version en cours de test.
# Les deux sont compiles sur la VM, avec les memes options.
#
# Parties en parallele : une par coeur physique (sur c2d, deux vCPU partagent un
# coeur ; sur t2d, un vCPU est un coeur), sauf si --workers est passe a l'arene.
#
# Quota du projet : 32 vCPU toutes regions confondues, dont 2 pour la VM du bot.
# D'ou 16 vCPU au plus ici (une c2d-highcpu-32 est refusee).
#
# Garde-fous de cout : la VM est supprimee a la fin du script (meme sur erreur
# ou Ctrl+C), et GCP la supprime de toute facon apres --max-run (6 h par
# defaut). Une VM Spot peut aussi etre arretee par Google a tout moment : le
# journal, recopie localement a chaque point d'avancement, garde les parties
# deja jouees.
#
# Portable eteint : avec --detach, le script rend la main des que la premiere
# partie est jouee (ou apres 8 min d'attente) et ne supprime plus la VM, que sa
# propre fermeture supprimerait sinon. Le match continue seul ; GCP supprime la
# VM apres --max-run, a regler un peu au-dessus de la duree prevue. Avec
# --bucket, le journal reste lisible dans GCS apres la suppression.
#
# Usage (Git Bash, depuis n'importe ou dans le depot) :
#   tools/gcp_arena.sh [options] -- <arguments de tools.arena>
#   tools/gcp_arena.sh -- --bot-a cpp-dev --bot-b cpp --tc 60+1 --openings --games 400
#   tools/gcp_arena.sh -- --bot-a cpp --bot-b cpp --book-a lichess-bot-service/book.bin --tc 60+1 --games 200
#
# Options :
#   --machine TYPE   type de VM (defaut : c2d-highcpu-16, 8 coeurs, ~0,10 $/h en
#                    Spot a europe-west1 fin 2026 selon gcloud-compute.com ;
#                    t2d-standard-16 : 16 coeurs mais ~0,45 $/h)
#   --zone ZONE      (defaut : europe-west1-b)
#   --ref REF        commit du moteur de reference `cpp` (defaut : HEAD)
#   --max-run DUREE  duree de vie maximale de la VM (defaut : 6h)
#   --keep           ne pas supprimer la VM a la fin (pour deboguer)
#   --detach         rendre la main une fois le match lance (le portable peut s'eteindre)
#   --tool NOM       module lance a la place de tools.arena (ex. spsa : reglage
#                    SPSA, tools/spsa.py ; arena_queue : plusieurs matchs a la
#                    suite, tools/arena_queue.py) ; il recoit aussi --workers
#   --bucket gs://B/P  la VM y depose aussi son journal toutes les 10 min
#                    (P/<nom de la VM>/arena-<heure>.log) : il survit a la
#                    suppression de la VM si le portable dort. Demande
#                    --service-account, avec le droit d'ecrire dans B.
#   --service-account SA  compte de service de la VM (sinon : aucun)
#   --dry-run        preparer le paquet et afficher le script distant, sans creer de VM
#   -y, --yes        ne pas demander de confirmation
#
# Le journal du match est ecrit dans data/<nom de la VM>.log.
set -euo pipefail

PROJECT=taudambot-chess
ZONE=europe-west1-b
MACHINE=c2d-highcpu-16
MAX_RUN=6h
REF=HEAD
KEEP=0
DETACH=0
TOOL=arena
BUCKET=
SERVICE_ACCOUNT=
YES=0
DRY_RUN=0
POLL_SECONDS=120

usage() { sed -n '2,/^set -euo/p' "$0" | sed '$d; s/^# \{0,1\}//'; }

while [[ $# -gt 0 ]]; do
  case $1 in
    --machine) MACHINE=$2; shift 2 ;;
    --zone) ZONE=$2; shift 2 ;;
    --ref) REF=$2; shift 2 ;;
    --max-run) MAX_RUN=$2; shift 2 ;;
    --keep) KEEP=1; shift ;;
    --detach) DETACH=1; shift ;;
    --tool) TOOL=$2; shift 2 ;;
    --bucket) BUCKET=${2%/}; shift 2 ;;
    --service-account) SERVICE_ACCOUNT=$2; shift 2 ;;
    --dry-run) DRY_RUN=1; shift ;;
    -y|--yes) YES=1; shift ;;
    -h|--help) usage; exit 0 ;;
    --) shift; break ;;
    *) echo "Option inconnue : $1 (les arguments de l'arene vont apres --)" >&2; exit 2 ;;
  esac
done
ARENA_ARGS=("$@")
if [[ ${#ARENA_ARGS[@]} -eq 0 ]]; then
  usage
  exit 2
fi

[[ -z $BUCKET || ( $BUCKET == gs://* && -n $SERVICE_ACCOUNT ) ]] \
  || { echo "--bucket : gs://BUCKET[/PREFIXE] attendu, avec --service-account" >&2; exit 2; }
ROOT=$(git rev-parse --show-toplevel)
cd "$ROOT"
git rev-parse --verify --quiet "$REF^{commit}" >/dev/null || { echo "Commit introuvable : $REF" >&2; exit 2; }

# Un nom de VM n'accepte pas les « _ ».
NAME=${TOOL//_/-}-$(date +%Y%m%d-%H%M%S)
LOG_LOCAL=data/$NAME.log
WORK=$(mktemp -d)
mkdir -p data

# gcloud est un programme Windows : on lui donne des chemins relatifs, depuis
# le bon dossier (un chemin "C:\..." passerait pour "instance:chemin").
gc() { gcloud --project "$PROJECT" --quiet "$@"; }
vm_ssh() { gc compute ssh "$NAME" --zone "$ZONE" --strict-host-key-checking=no --command "$1"; }
fetch_log() {
  (cd "$ROOT/data" && gc compute scp --zone "$ZONE" --strict-host-key-checking=no \
    "$NAME:arena.log" "$NAME.log" >/dev/null 2>&1) || true
}

# --- 1. Paquet : arbre de travail + fichiers cites par l'arene + moteur de reference.
: > "$WORK/files"
while IFS= read -r -d '' path; do
  [[ -f $path ]] && printf '%s\0' "$path" >> "$WORK/files"
done < <(git ls-files -z --cached --others --exclude-standard)
EXTRA=()
for arg in "${ARENA_ARGS[@]}"; do
  if [[ $arg != /* && $arg != *:* && -f $arg ]] && ! git ls-files --error-unmatch -- "$arg" >/dev/null 2>&1; then
    printf '%s\0' "$arg" >> "$WORK/files"
    EXTRA+=("$arg")
  fi
done
tar -czf "$WORK/src.tgz" --null -T "$WORK/files"
git archive --format=tar -o "$WORK/engine-ref.tar" "$REF" engine/

# Script execute sur la VM. Les arguments de l'arene sont reecrits avec %q.
QUOTED_ARGS=$(printf ' %q' "${ARENA_ARGS[@]}")
cat > "$WORK/run.sh" <<EOF
#!/bin/bash
set -euo pipefail
cd ~
exec > >(tee -a setup.log) 2>&1
# Un echec de l'installation doit aussi etre vu par le script local, sinon il
# attendrait jusqu'a la fin de --max-run.
trap 'code=\$?; [[ -f ~/arena.exit ]] || echo "installation:\$code" > ~/arena.exit' EXIT
# Au demarrage, les mises a jour automatiques de Debian peuvent tenir le verrou d'apt.
APT='sudo DEBIAN_FRONTEND=noninteractive apt-get -o DPkg::Lock::Timeout=300 -qq'
\$APT update
\$APT install -y g++ make python3-venv >/dev/null
rm -rf repo ref && mkdir -p repo ref
tar -xzf src.tgz -C repo
tar -xf engine-ref.tar -C ref
cd repo
python3 -m venv venv
venv/bin/pip install -q -r requirements.txt
# -march=native : les moteurs tournent sur la machine qui les compile. -flto
# comme en production (sans la PGO) : sinon une fonction deplacee dans un en-tete
# donnerait ici une vitesse qu'elle ne donne pas en ligne.
FLAGS='-O3 -std=c++14 -march=native -flto=auto -Wall -Wextra'
make -C ../ref/engine build/taudambot build/perft CXXFLAGS="\$FLAGS"
make -C engine BUILD=build-dev build-dev/taudambot build-dev/perft CXXFLAGS="\$FLAGS"
../ref/engine/build/perft suite 4
engine/build-dev/perft suite 4
mkdir -p engine/build
cp ../ref/engine/build/taudambot engine/build/taudambot
WORKERS=\$(lscpu -p=Core,Socket | grep -v '^#' | sort -u | wc -l)
echo "Moteurs compiles, \$WORKERS parties en parallele"
BUCKET_PATH=${BUCKET#gs://}
# Copie du journal dans GCS par l'API JSON, avec le jeton du compte de service
# de la VM. Un nom par copie : le droit objectCreator ne permet pas d'ecraser.
upload_log() {
  [[ -n \$BUCKET_PATH && -f ~/arena.log ]] || return 0
  local token bucket=\${BUCKET_PATH%%/*} prefix=\${BUCKET_PATH#*/}
  [[ \$prefix == "\$BUCKET_PATH" ]] && prefix=
  token=\$(curl -sf -H 'Metadata-Flavor: Google' \
    http://metadata.google.internal/computeMetadata/v1/instance/service-accounts/default/token \
    | sed -E 's/.*"access_token":"([^"]+)".*/\1/') || return 0
  curl -sf --retry 3 -X POST --data-binary @\$HOME/arena.log -H "Authorization: Bearer \$token" \
    -H 'Content-Type: text/plain' \
    "https://storage.googleapis.com/upload/storage/v1/b/\$bucket/o?uploadType=media&name=\${prefix:+\$prefix/}$NAME/arena-\$(date +%Y%m%d-%H%M%S).log" > /dev/null || true
}
if [[ -n \$BUCKET_PATH ]]; then
  ( while sleep 600; do upload_log; done ) &
fi
venv/bin/python -u -m tools.$TOOL --workers "\$WORKERS"$QUOTED_ARGS > ~/arena.log 2>&1 && status=0 || status=\$?
upload_log
echo \$status > ~/arena.exit
# Detache, plus personne ne supprime la VM avant --max-run : elle s'eteint seule
# (plus de vCPU factures ; une VM arretee reste a supprimer a la main).
if [[ $DETACH -eq 1 ]]; then sudo shutdown -h +10; fi
EOF

echo "VM Spot $NAME : $MACHINE, zone $ZONE, projet $PROJECT, supprimee au plus tard apres $MAX_RUN"
echo "Moteur cpp = engine/ au commit $(git rev-parse --short "$REF") ; cpp-dev = engine/ de l'arbre de travail"
echo "Paquet : $(tr -cd '\0' < "$WORK/files" | wc -c) fichiers, $(du -h "$WORK/src.tgz" | cut -f1)${EXTRA[*]:+ (en plus : ${EXTRA[*]})}"
echo "tools.$TOOL :$QUOTED_ARGS"
[[ -n $BUCKET ]] && echo "Journal copie toutes les 10 min dans $BUCKET/$NAME/"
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

# --- 2. VM. La suppression est garantie par le trap, et par GCP apres MAX_RUN.
cleanup() {
  status=$?
  if [[ -n ${CREATED:-} && -n ${DETACHED:-} ]]; then
    fetch_log
    echo "VM $NAME laissee en marche : suppression par GCP apres $MAX_RUN${BUCKET:+, journal dans $BUCKET/$NAME/}"
  elif [[ -n ${CREATED:-} ]]; then
    fetch_log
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
  ACCOUNT_FLAGS=(--service-account="$SERVICE_ACCOUNT" --scopes=storage-rw)
else
  ACCOUNT_FLAGS=(--no-service-account --no-scopes)
fi
gc compute instances create "$NAME" --zone "$ZONE" --machine-type "$MACHINE" \
  --provisioning-model=SPOT --instance-termination-action=DELETE --max-run-duration="$MAX_RUN" \
  --image-family=debian-12 --image-project=debian-cloud --boot-disk-size=10GB \
  "${ACCOUNT_FLAGS[@]}" --labels=purpose=arena >/dev/null
CREATED=1
echo "VM creee, attente de SSH..."
for attempt in $(seq 1 20); do
  vm_ssh true >/dev/null 2>&1 && break
  [[ $attempt -eq 20 ]] && { echo "SSH injoignable sur $NAME" >&2; exit 1; }
  sleep 10
done

# --- 3. Envoi et lancement en arriere-plan sur la VM (le match survit a une coupure SSH).
(cd "$WORK" && gc compute scp --zone "$ZONE" --strict-host-key-checking=no src.tgz engine-ref.tar run.sh "$NAME:." >/dev/null)
vm_ssh "setsid nohup bash run.sh > /dev/null 2>&1 < /dev/null &"
echo "Match lance. Journal local : $LOG_LOCAL (recopie toutes les $((POLL_SECONDS / 60)) min)"

# --- 4. Suivi jusqu'a la fin du match (avec --detach : jusqu'a la premiere partie).
[[ $DETACH -eq 1 ]] && POLL_SECONDS=30
STARTED=$SECONDS
while true; do
  sleep "$POLL_SECONDS"
  # Seul un "was not found" prouve que la VM n'existe plus. Toute autre erreur
  # (reseau coupe, portable qui sort de veille) est passagere : on reessaie.
  if ! described=$(gc compute instances describe "$NAME" --zone "$ZONE" --format="value(status)" 2>&1); then
    if [[ $described != *"was not found"* ]]; then
      echo "$(date +%H:%M) : GCP injoignable, nouvel essai dans $((POLL_SECONDS / 60)) min"
      continue
    fi
    echo "La VM a disparu (reprise par Google ou duree maximale atteinte). Parties deja jouees : $LOG_LOCAL" >&2
    CREATED=
    exit 1
  fi
  # Une seule ligne "statut|parties|derniere ligne d'installation" : sous Windows,
  # les fins de ligne renvoyees par SSH ne sont pas fiables.
  state=$(vm_ssh 'n=$(grep -cE "^(Partie|Paire)" arena.log 2>/dev/null); echo "$(cat arena.exit 2>/dev/null || echo running)|${n:-0}|$(tail -1 setup.log 2>/dev/null | tr -d "|")"' 2>/dev/null \
    | tr -d '\r\n' || true)
  fetch_log
  [[ -n $state ]] || state="ssh ?|?|"
  IFS='|' read -r status games last <<<"$state"
  echo "$(date +%H:%M) : ${games:-?} parties jouees${last:+ ($last)}"
  if [[ $DETACH -eq 1 && $status == running ]] && { [[ $games =~ ^[0-9]+$ && $games -gt 0 ]] || (( SECONDS - STARTED > 480 )); }; then
    [[ $games =~ ^[0-9]+$ && $games -gt 0 ]] && tail -n 3 "$LOG_LOCAL" 2>/dev/null
    DETACHED=1
    exit 0
  fi
  if [[ $status != running && $status != "ssh ?" ]]; then
    echo
    tail -n 14 "$LOG_LOCAL" 2>/dev/null || true
    if [[ $status != 0 ]]; then
      echo "L'arene s'est terminee en erreur ($status). Installation : voir setup.log sur la VM (--keep pour la garder)." >&2
      vm_ssh 'tail -30 setup.log' 2>/dev/null || true
      exit 1
    fi
    exit 0
  fi
done
