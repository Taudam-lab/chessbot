#!/bin/bash
# Entraine un reseau NNUE (tools/train_nnue768.py) sur une VM Spot GCP avec GPU,
# a partir des donnees de datagen deposees dans GCS, puis supprime la VM.
#
# La VM (image Deep Learning de Google : pilote NVIDIA, CUDA et PyTorch deja
# installes) copie les tranches du bucket, entraine avec --device cuda et
# depose dans gs://<bucket>/nets/<nom>/ le reseau de chaque epoque
# (<nom>-eN.bin) des qu'il est ecrit, puis le reseau final, ses poids (.pt) et
# le journal. Le portable suit l'entrainement et rapatrie les reseaux dans
# data/nnue/ ; s'il se met en veille, rien n'est perdu (tout est dans GCS).
#
# Compte de service : doit pouvoir lire le bucket et y creer des objets
# (storage.objectViewer + storage.objectCreator ; pas d'ecrasement : chaque
# fichier depose a un nom unique).
#
# Garde-fous de cout : VM supprimee a la fin du script (meme sur erreur ou
# Ctrl+C), et par GCP de toute facon apres --hours.
#
# Portable eteint : avec --detach, le script rend la main des que l'entrainement
# tourne et ne supprime plus la VM (sinon, sa propre fermeture la supprimerait).
# Reseaux, poids et journaux de chaque epoque arrivent dans GCS ; la VM s'eteint
# a la fin (seul le disque reste facture, la supprimer), et elle est
# supprimee par GCP apres --hours, a regler un peu au-dessus de la duree prevue.
#
# Usage (Git Bash, depuis n'importe ou dans le depot) :
#   tools/gcp_train.sh --name net2 [options] [-- <arguments de train_nnue768>]
#   tools/gcp_train.sh --name net2 -- --epochs 4 --shuffle-files 32
#
# Options :
#   --name NOM            nom du reseau (obligatoire) : data/nnue/NOM.bin en local
#   --data gs://B/P       donnees (defaut : gs://taudambot-chess-nnue/gen2), tous les .zst dessous ;
#                         repetable (ex. gen2 puis gen3), meme bucket pour tous
#   --machine TYPE        (defaut : g2-standard-16 : 16 vCPU, 64 Go, 1 GPU L4)
#   --accelerator SPEC    pour une machine sans GPU integre, ex. type=nvidia-tesla-t4,count=1
#   --zone ZONE           (defaut : europe-west1-b)
#   --hours H             duree maximale de la VM (defaut : 8), en heures ou 8h30m
#   --disk GO             disque de la VM (defaut : 200) : compter 85 Go par milliard de positions,
#                         .zst et .pos compris, plus l'image systeme
#   --service-account SA  (defaut : chessbot-datagen@taudambot-chess.iam.gserviceaccount.com)
#   --continue            reprendre apres la derniere epoque deja dans gs://<bucket>/nets/NOM/ (VM reprise
#                         par Google) ; repart de zero s'il n'y en a aucune. Memes arguments qu'au depart.
#   --from gs://B/X.pt    partir des poids d'un reseau existant (meme architecture) au lieu de zero ; avec
#                         --continue, ne sert que si aucune epoque n'est encore deposee
#   --keep                ne pas supprimer la VM a la fin (pour deboguer)
#   --detach              lancer puis rendre la main (le portable peut s'eteindre)
#   --dry-run             afficher le script distant, sans creer de VM
#   -y, --yes             ne pas demander de confirmation
set -euo pipefail

PROJECT=taudambot-chess
ZONE=europe-west1-b
MACHINE=g2-standard-16
ACCELERATOR=
HOURS=8
DISK=200
DATA=()
SERVICE_ACCOUNT=chessbot-datagen@taudambot-chess.iam.gserviceaccount.com
IMAGE_FAMILY=pytorch-2-9-cu129-ubuntu-2204-nvidia-580
NET=
KEEP=0
DETACH=0
CONTINUE=0
FROM=
YES=0
DRY_RUN=0
POLL_SECONDS=300

usage() { sed -n '2,/^set -euo/p' "$0" | sed '$d; s/^# \{0,1\}//'; }

while [[ $# -gt 0 ]]; do
  case $1 in
    --name) NET=$2; shift 2 ;;
    --data) DATA+=("${2%/}"); shift 2 ;;
    --machine) MACHINE=$2; shift 2 ;;
    --accelerator) ACCELERATOR=$2; shift 2 ;;
    --zone) ZONE=$2; shift 2 ;;
    --hours) HOURS=$2; shift 2 ;;
    --disk) DISK=$2; shift 2 ;;
    --service-account) SERVICE_ACCOUNT=$2; shift 2 ;;
    --continue) CONTINUE=1; shift ;;
    --from) FROM=$2; shift 2 ;;
    --keep) KEEP=1; shift ;;
    --detach) DETACH=1; shift ;;
    --dry-run) DRY_RUN=1; shift ;;
    -y|--yes) YES=1; shift ;;
    -h|--help) usage; exit 0 ;;
    --) shift; break ;;
    *) echo "Option inconnue : $1 (les arguments de train_nnue768 vont apres --)" >&2; exit 2 ;;
  esac
done
TRAIN_ARGS=("$@")
[[ -n $NET && $NET =~ ^[A-Za-z0-9_-]+$ ]] || { echo "--name : nom simple obligatoire (lettres, chiffres, - et _)" >&2; exit 2; }
[[ ${#DATA[@]} -gt 0 ]] || DATA=(gs://taudambot-chess-nnue/gen2)
for d in "${DATA[@]}"; do
  [[ $d == gs://* ]] || { echo "--data : gs://BUCKET/PREFIXE attendu" >&2; exit 2; }
done
[[ -z $FROM || $FROM == gs://*.pt ]] || { echo "--from : gs://BUCKET/RESEAU.pt attendu" >&2; exit 2; }
[[ $HOURS =~ ^[1-9][0-9]*$ ]] && HOURS=${HOURS}h
[[ $HOURS =~ ^[1-9][0-9]*h([0-9]+m)?$ ]] || { echo "--hours : 8 ou 8h30m attendu" >&2; exit 2; }

[[ $DISK =~ ^[1-9][0-9]*$ ]] || { echo "--disk : nombre de Go attendu" >&2; exit 2; }

ROOT=$(git rev-parse --show-toplevel)
cd "$ROOT"

BUCKET=${DATA[0]#gs://}
BUCKET=gs://${BUCKET%%/*}
NETS=$BUCKET/nets/$NET
NAME=train-$NET-$(date +%Y%m%d-%H%M%S)
NAME=${NAME,,}
NAME=${NAME//_/-}
WORK=$(mktemp -d)
mkdir -p data/nnue

gc() { gcloud --project "$PROJECT" --quiet "$@"; }
vm_ssh() { gc compute ssh "$NAME" --zone "$ZONE" --strict-host-key-checking=no --command "$1"; }

# Rapatrie les reseaux deja ecrits sur la VM (un fichier par appel, cf. gcp_datagen.sh).
fetch_nets() {
  local remote
  # Seulement les fichiers deja deposes dans GCS (marque .sent) : ecriture finie.
  remote=$(vm_ssh 'ls out 2>/dev/null | sed -n "s/\.sent$//p" | tr "\n" " "' 2>/dev/null | tr -d '\r') || return 0
  for f in $remote $NET.log; do
    [[ -f data/nnue/$f && $f != "$NET.log" ]] && continue
    (cd data/nnue && gc compute scp --zone "$ZONE" --strict-host-key-checking=no "$NAME:out/$f" "$f.part" >/dev/null 2>&1) \
      && mv "data/nnue/$f.part" "data/nnue/$f" || rm -f "data/nnue/$f.part"
  done
}

# Copie de chaque dossier de donnees : les tranches sont rangees par VM de
# generation (noms uniques), data/*/*.zst les prend toutes.
COPY=
for d in "${DATA[@]}"; do
  COPY+="echo \"copie de $d...\"
gcloud storage cp -r \"$d/*\" data/ >> copy.log 2>&1 || { tail -5 copy.log; exit 1; }
"
done
QUOTED_ARGS=
[[ ${#TRAIN_ARGS[@]} -gt 0 ]] && QUOTED_ARGS=$(printf ' %q' "${TRAIN_ARGS[@]}")
cp tools/train_nnue768.py "$WORK/"
cat > "$WORK/run.sh" <<EOF
#!/bin/bash
set -euo pipefail
cd ~
exec > >(tee -a setup.log) 2>&1
trap 'code=\$?; [[ -f ~/train.exit ]] || echo "installation:\$code" > ~/train.exit; gcloud storage cp ~/setup.log "$NETS/$NET-setup.log" >/dev/null 2>&1; ((${DETACH})) && sudo poweroff' EXIT

# Le pilote NVIDIA s'installe au premier demarrage de l'image : on l'attend.
for i in \$(seq 1 60); do nvidia-smi >/dev/null 2>&1 && break; sleep 10; done
nvidia-smi --query-gpu=name,memory.total --format=csv,noheader

# Python de l'image qui a PyTorch avec CUDA ; a defaut, installation par pip.
PY=
for p in /opt/conda/bin/python /opt/*/bin/python3 python3; do
  if command -v \$p >/dev/null && \$p -c 'import torch; assert torch.cuda.is_available()' 2>/dev/null; then PY=\$p; break; fi
done
if [[ -z \$PY ]]; then
  echo "PyTorch + CUDA introuvable dans l'image : installation par pip"
  python3 -m venv ~/venv && ~/venv/bin/pip install -q torch numpy zstandard
  PY=~/venv/bin/python
fi
\$PY -c 'import zstandard, numpy' 2>/dev/null || \$PY -m pip install -q zstandard numpy
echo "Python : \$PY (\$(\$PY -c 'import torch; print(torch.__version__)'))"

mkdir -p data out
${COPY}echo "\$(find data -name '*.zst' | wc -l) tranches, \$(du -sh data | cut -f1)"

# --continue : poids et optimiseur de la derniere epoque deposee. Marques .sent :
# deja dans GCS, a ne pas redeposer.
RESUME=()
if [[ -n "$FROM" ]]; then
  gcloud storage cp "$FROM" out/depart.pt
  RESUME=(--resume out/depart.pt)
fi
if ((${CONTINUE})); then
  for n in \$(gcloud storage ls "$NETS/$NET-e*.opt.pt" 2>/dev/null | sed -n 's/.*-e\([0-9]*\)\.opt\.pt\$/\1/p' | sort -rn); do
    gcloud storage cp "$NETS/$NET-e\$n.pt" "$NETS/$NET-e\$n.opt.pt" out/ >/dev/null 2>&1 || continue
    touch "out/$NET-e\$n.pt.sent" "out/$NET-e\$n.opt.pt.sent"
    RESUME=(--resume "out/$NET-e\$n.pt" --start-epoch "\$n")
    break
  done
fi
echo "depart : \${RESUME[*]:-poids tires au hasard}"

# Depose chaque reseau d'epoque, ses poids et le journal du moment des qu'ils
# sont ecrits (noms uniques : pas d'ecrasement).
(
  while [[ ! -f ~/train.exit ]]; do
    for f in out/$NET-e*.bin out/$NET-e*.pt; do
      [[ -f \$f && ! -f \$f.sent ]] || continue
      sleep 5  # laisse finir l'ecriture
      gcloud storage cp "\$f" "$NETS/" >/dev/null 2>&1 && touch "\$f.sent"
      if [[ \$f == *.bin ]]; then gcloud storage cp out/$NET.log "$NETS/\$(basename "\$f" .bin).log" >/dev/null 2>&1 || true; fi
    done
    sleep 60
  done
) &

set +e
\$PY train_nnue768.py --data "data/*/*.zst" --device cuda --threads \$(nproc) --out out/$NET$QUOTED_ARGS \${RESUME[@]+"\${RESUME[@]}"} 2>&1 | tee out/$NET.log
code=\${PIPESTATUS[0]}
set -e
for f in out/$NET-e*.bin out/$NET-e*.pt out/$NET.bin out/$NET.pt out/$NET.log; do
  if [[ -f \$f && ! -f \$f.sent ]]; then gcloud storage cp "\$f" "$NETS/" >/dev/null 2>&1 && touch "\$f.sent" || true; fi
done
echo \$code > ~/train.exit
EOF

echo "VM Spot $NAME : $MACHINE${ACCELERATOR:+ + $ACCELERATOR}, disque $DISK Go, zone $ZONE, projet $PROJECT (supprimee au plus tard apres $HOURS)"
echo "Donnees : ${DATA[*]}  ->  reseaux : $NETS/ et data/nnue/$NET*.bin"
echo "train_nnue768 :${QUOTED_ARGS:- (options par defaut)} --device cuda${FROM:+ ; depart : $FROM}"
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

cleanup() {
  status=$?
  if [[ -n ${CREATED:-} && -n ${DETACHED:-} ]]; then
    echo "VM $NAME laissee en marche : resultats dans $NETS/, suppression par GCP apres $HOURS"
  elif [[ -n ${CREATED:-} ]]; then
    fetch_nets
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

ACCEL_FLAGS=()
[[ -n $ACCELERATOR ]] && ACCEL_FLAGS=(--accelerator="$ACCELERATOR")
gc compute instances create "$NAME" --zone "$ZONE" --machine-type "$MACHINE" ${ACCEL_FLAGS[@]+"${ACCEL_FLAGS[@]}"} \
  --maintenance-policy=TERMINATE --provisioning-model=SPOT --instance-termination-action=DELETE \
  --max-run-duration="$HOURS" \
  --image-family="$IMAGE_FAMILY" --image-project=deeplearning-platform-release \
  --boot-disk-size="${DISK}GB" --boot-disk-type=pd-ssd --metadata=install-nvidia-driver=True \
  --service-account="$SERVICE_ACCOUNT" --scopes=storage-rw --labels=purpose=train >/dev/null
CREATED=1
echo "VM creee, attente de SSH..."
for attempt in $(seq 1 30); do
  vm_ssh true >/dev/null 2>&1 && break
  [[ $attempt -eq 30 ]] && { echo "SSH injoignable sur $NAME" >&2; exit 1; }
  sleep 10
done

(cd "$WORK" && gc compute scp --zone "$ZONE" --strict-host-key-checking=no train_nnue768.py run.sh "$NAME:." >/dev/null)
vm_ssh "setsid nohup bash run.sh > /dev/null 2>&1 < /dev/null &"
if [[ $DETACH -eq 1 ]]; then
  DETACHED=1
  exit 0
fi
echo "Entrainement lance. Point toutes les $((POLL_SECONDS / 60)) min."

while true; do
  sleep "$POLL_SECONDS"
  # Seul un "was not found" prouve que la VM n'existe plus (cf. gcp_arena.sh).
  if ! described=$(gc compute instances describe "$NAME" --zone "$ZONE" --format="value(status)" 2>&1); then
    if [[ $described != *"was not found"* ]]; then
      echo "$(date +%H:%M) : GCP injoignable, nouvel essai dans $((POLL_SECONDS / 60)) min"
      continue
    fi
    echo "La VM a disparu (reprise par Google ou duree maximale atteinte). Reseaux deja deposes : $NETS/" >&2
    CREATED=
    exit 1
  fi
  state=$(vm_ssh 'echo "$(cat train.exit 2>/dev/null || echo running)|$(tail -1 setup.log 2>/dev/null | tr -d "|")"' 2>/dev/null | tr -d '\r\n' || true)
  [[ -n $state ]] || state="ssh ?|"
  IFS='|' read -r status last <<<"$state"
  fetch_nets
  echo "$(date +%H:%M) : ${last:-?}"
  if [[ $status != running && $status != "ssh ?" ]]; then
    if [[ $status != 0 ]]; then
      echo "L'entrainement s'est termine en erreur ($status)." >&2
      vm_ssh 'tail -30 setup.log' 2>/dev/null || true
      exit 1
    fi
    echo "Termine : $(ls data/nnue | grep -c "^$NET") fichiers dans data/nnue/, et dans $NETS/"
    exit 0
  fi
done
