"""Fait jouer le bot dans une arene Lichess. Tourne sur la VM du bot, en root.

Lichess n'apparie un bot absent de la page du tournoi que s'il le demande
(POST /api/tournament/{id}/join avec pairMeAsap), et la demande expire au bout
d'environ une minute. Le script la renouvelle donc entre les parties. Pendant
l'arene, le bot ne lance ni n'accepte aucun defi : il n'a qu'un coeur.

Deroulement, a partir de l'heure de debut lue sur Lichess :
    debut - 30 min  inscription (le compte doit etre dans l'equipe demandee) ;
                    si elle est refusee, le bot en ligne n'est pas touche
    ensuite         attend la fin de la partie en cours, relance sans defis
    fin + 5 min     attend la fin de la partie en cours, remet la configuration
                    normale (script de demarrage de la VM)

Usage :
    sudo python3 arene.py --essai ID   # verifie tout, inscrit, ne relance rien
    sudo systemd-run --unit=arene python3 /var/lib/chessbot/arene.py ID
    sudo python3 arene.py --filet      # remet la configuration normale si besoin

Journal : sudo journalctl -u arene
"""

import base64
import json
import os
import subprocess
import sys
import time
import urllib.error
import urllib.parse
import urllib.request
from datetime import datetime, timezone

COMPTE = "taudambot"
CONTENEUR = "lichess-bot"
CONFIG_ARENE = "/var/lib/chessbot/config-arene.yml"
METADATA = "http://metadata.google.internal/computeMetadata/v1/"
LICHESS = "https://lichess.org"

AVANCE = 30 * 60  # preparation avant le debut
DERNIERE_INSCRIPTION = 20 * 60  # apres le debut, on renonce
DERNIERE_BASCULE = 40 * 60
MARGE_FIN = 5 * 60
# Lichess accepte 30 demandes par tranche de 10 min et oublie une demande au
# bout de 70 s : une toutes les 25 s au plus respecte les deux.
ECART_DEMANDES = 25


def log(message):
    print(datetime.now(timezone.utc).strftime("%FT%TZ"), message, flush=True)


def requete(url, donnees=None, entetes=None):
    """Renvoie (code HTTP, texte) ; code 0 si le reseau a echoue."""
    corps = None if donnees is None else urllib.parse.urlencode(donnees).encode()
    demande = urllib.request.Request(url, data=corps, headers=entetes or {})
    try:
        with urllib.request.urlopen(demande, timeout=15) as reponse:
            return reponse.status, reponse.read().decode()
    except urllib.error.HTTPError as erreur:
        return erreur.code, erreur.read().decode(errors="replace")
    except OSError as erreur:
        return 0, str(erreur)


def lire_jeton():
    """Jeton Lichess depuis Secret Manager, comme startup.sh."""
    google = {"Metadata-Flavor": "Google"}
    projet = requete(METADATA + "project/project-id", entetes=google)[1]
    compte = requete(METADATA + "instance/service-accounts/default/token", entetes=google)[1]
    code, texte = requete(
        "https://secretmanager.googleapis.com/v1/projects/%s/secrets/lichess-bot-token/versions/latest:access" % projet,
        entetes={"Authorization": "Bearer " + json.loads(compte)["access_token"]},
    )
    if code != 200:
        raise RuntimeError("jeton Lichess illisible (code %s)" % code)
    return base64.b64decode(json.loads(texte)["payload"]["data"]).decode().strip()


def lire_arene(identifiant):
    code, texte = requete("%s/api/tournament/%s" % (LICHESS, identifiant))
    if code != 200:
        raise RuntimeError("arene %s illisible (code %s)" % (identifiant, code))
    arene = json.loads(texte)
    debut = datetime.strptime(arene["startsAt"], "%Y-%m-%dT%H:%M:%SZ").replace(tzinfo=timezone.utc).timestamp()
    return arene["fullName"], debut, debut + arene["minutes"] * 60


def rejoindre(identifiant, jeton, jouer):
    return requete(
        "%s/api/tournament/%s/join" % (LICHESS, identifiant),
        donnees={"pairMeAsap": "true" if jouer else "false"},
        entetes={"Authorization": "Bearer " + jeton},
    )


def libre():
    """Vrai si Lichess confirme que le bot ne joue pas (faux en cas de doute)."""
    code, texte = requete("%s/api/users/status?ids=%s" % (LICHESS, COMPTE))
    if code != 200:
        return False
    etats = json.loads(texte)
    return bool(etats) and not etats[0].get("playing", False)


def attendre_libre(limite):
    while time.time() < limite:
        if libre():
            time.sleep(2)
            if libre():
                return True
        time.sleep(5)
    return False


def docker(*arguments, **options):
    resultat = subprocess.run(
        ("docker",) + arguments, stdout=subprocess.PIPE, stderr=subprocess.PIPE, universal_newlines=True, **options
    )
    if resultat.returncode != 0:
        raise RuntimeError("docker %s : %s" % (arguments[0], resultat.stderr.strip()[-500:]))
    return resultat.stdout.strip()


def ecrire_config(image):
    """Configuration de l'image, sans defis envoyes ni acceptes."""
    texte = docker("run", "--rm", "--entrypoint", "cat", image, "/lichess-bot/config.yml")
    for ancien, nouveau in (
        ("  allow_matchmaking: true", "  allow_matchmaking: false"),
        # Seul adversaire accepte : le bot lui-meme. Les autres defis sont refuses.
        ("  accept_bot: true", "  accept_bot: true\n  allow_list:\n    - %s" % COMPTE),
    ):
        if texte.count(ancien) != 1:
            raise RuntimeError("config.yml inattendu : %r" % ancien)
        texte = texte.replace(ancien, nouveau)
    with open(CONFIG_ARENE, "w") as fichier:
        fichier.write(texte + "\n")


def verifier_config(image):
    """Fait relire la configuration par lichess-bot lui-meme."""
    programme = (
        "from lib.config import load_config; c = load_config('config.yml'); "
        "assert c.matchmaking.allow_matchmaking is False; assert c.challenge.allow_list == ['%s']; print('ok')" % COMPTE
    )
    sortie = docker(
        "run", "--rm", "--cpu-shares", "2", "-v", CONFIG_ARENE + ":/lichess-bot/config.yml:ro",
        "--entrypoint", "python3", image, "-c", programme,
    )
    if not sortie.endswith("ok"):
        raise RuntimeError("configuration refusee : " + sortie[-300:])


def lancer_mode_arene(image, jeton):
    docker("rm", "-f", CONTENEUR)
    docker(
        "run", "-d", "--name", CONTENEUR, "--restart=always", "-e", "LICHESS_BOT_TOKEN",
        "-v", CONFIG_ARENE + ":/lichess-bot/config.yml:ro", "--log-driver=gcplogs", image,
        env=dict(os.environ, LICHESS_BOT_TOKEN=jeton),
    )


def en_mode_arene():
    return CONFIG_ARENE in docker("inspect", "--format", "{{json .HostConfig.Binds}}", CONTENEUR)


def remettre_config_normale(limite):
    if not attendre_libre(limite):
        log("bot jamais libre avant la limite, configuration normale remise quand meme")
    code = subprocess.run(["google_metadata_script_runner", "startup"]).returncode
    log("configuration normale remise (code %s) : %s" % (code, docker("ps", "--format", "{{.Image}} {{.Status}}")))


def jouer(identifiant, jeton, debut, fin):
    """Demande une partie des que le bot est libre, jusqu'a la fin de l'arene."""
    prochaine = debut - ECART_DEMANDES
    while time.time() < fin:
        if time.time() >= prochaine and libre():
            code, texte = rejoindre(identifiant, jeton, jouer=True)
            log("demande de partie : code %s%s" % (code, "" if code == 200 else " " + texte[:200]))
            prochaine = time.time() + (120 if code == 429 else ECART_DEMANDES)
        time.sleep(5)


def arene(identifiant):
    nom, debut, fin = lire_arene(identifiant)
    log("%s, debut dans %d min" % (nom, (debut - time.time()) / 60))
    time.sleep(max(0, debut - AVANCE - time.time()))

    jeton = lire_jeton()
    while True:
        code, texte = rejoindre(identifiant, jeton, jouer=False)
        if code == 200:
            break
        log("inscription refusee (code %s) : %s" % (code, texte[:200]))
        if time.time() > debut + DERNIERE_INSCRIPTION:
            log("abandon : pas inscrit, bot en ligne non modifie")
            return
        time.sleep(120)
    log("inscrit")

    image = docker("inspect", "--format", "{{.Config.Image}}", CONTENEUR)
    ecrire_config(image)
    verifier_config(image)
    if not attendre_libre(debut + DERNIERE_BASCULE):
        log("abandon : bot jamais libre, bot en ligne non modifie")
        return
    try:
        lancer_mode_arene(image, jeton)
        log("bot relance sans defis (%s)" % image)
        jouer(identifiant, jeton, debut, fin)
        log("arene finie")
        time.sleep(max(0, fin + MARGE_FIN - time.time()))
    finally:
        remettre_config_normale(time.time() + 3600)


def essai(identifiant):
    nom, debut, _ = lire_arene(identifiant)
    log("%s, debut dans %d min" % (nom, (debut - time.time()) / 60))
    image = docker("inspect", "--format", "{{.Config.Image}}", CONTENEUR)
    ecrire_config(image)
    verifier_config(image)
    log("configuration d'arene valide pour %s" % image)
    log("bot libre : %s ; mode arene : %s" % (libre(), en_mode_arene()))
    log("inscription : code %s %s" % rejoindre(identifiant, lire_jeton(), jouer=False))


def filet():
    if en_mode_arene():
        log("mode arene encore actif, remise de la configuration normale")
        remettre_config_normale(time.time() + 3600)
    else:
        log("configuration deja normale")


if __name__ == "__main__":
    if sys.argv[1:] == ["--filet"]:
        filet()
    elif len(sys.argv) == 3 and sys.argv[1] == "--essai":
        essai(sys.argv[2])
    elif len(sys.argv) == 2 and not sys.argv[1].startswith("-"):
        arene(sys.argv[1])
    else:
        sys.exit(__doc__)
