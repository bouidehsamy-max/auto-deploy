"""
verifier.py — Script de vérification post-déploiement

Usage :
    python verifier.py                          → vérifie tous les équipements
    python verifier.py configs/routeur-labo.xml → vérifie un équipement précis
"""

import os
import sys
import subprocess

import config
import utils
from deploy import ping


# ─────────────────────────────────────────────
# Vérification réelle via SSH
# ─────────────────────────────────────────────

def verifier_equipement(chemin_xml, chemin_backup=None):
    """
    Se connecte à l'équipement via SSH, exécute la commande de vérification,
    cherche les mots-clés attendus dans la sortie, et sauvegarde le log XML.
    Si la vérification échoue et qu'un backup est disponible, rollback automatique.
    """
    equipement = utils.charger_equipement(chemin_xml)
    if equipement is None:
        return

    utilisateur = equipement["utilisateur"]
    ip          = equipement["ip"]

    print(f"\n{'-' * 50}")
    print(f"  Verification : {equipement['nom']}  ({ip})")
    print(f"  Commande     : {equipement['commande_verif']}")
    print(f"  Mots-cles    : {', '.join(equipement['mots_cles'])}")
    print(f"{'-' * 50}")

    # Ping avant SSH
    print(f"  Ping {ip}...", end=" ", flush=True)
    if not ping(ip):
        print("ECHEC")
        print(f"  [ERREUR] Equipement injoignable. Verification annulee.")
        horodatage = utils.horodatage()
        log = {
            "horodatage":      horodatage,
            "equipement":      equipement["nom"],
            "ip":              ip,
            "type":            equipement["type"],
            "statut":          "echec",
            "nb_commandes":    1,
            "commandes":       [equipement["commande_verif"]],
            "sortie":          "",
            "erreurs":         f"Ping echoue - {ip} injoignable.",
            "mode_simulation": False,
        }
        nom_fichier_log = utils.creer_nom_fichier_log(equipement["nom"], type_log="verif")
        utils.sauvegarder_log_xml(log, os.path.join(config.DOSSIER_LOGS, nom_fichier_log))
        return
    print("OK")

    print(f"  Connexion SSH a {utilisateur}@{ip}...")

    commande   = equipement["commande_verif"] + "\n"
    horodatage = utils.horodatage()
    sortie     = None
    erreurs    = ""

    try:
        resultat = subprocess.run(
            ["ssh", "-o", "StrictHostKeyChecking=no", "-o", "MACs=hmac-sha1", f"{utilisateur}@{ip}"],
            input=commande,
            capture_output=True,
            text=True,
            timeout=config.TIMEOUT_SSH,
        )
        sortie  = resultat.stdout
        erreurs = resultat.stderr.strip()

    except subprocess.TimeoutExpired:
        erreurs = f"Delai SSH depasse ({config.TIMEOUT_SSH}s)."
    except FileNotFoundError:
        erreurs = "Commande 'ssh' introuvable."
    except Exception as e:
        erreurs = f"Erreur inattendue : {e}"

    if sortie is None:
        print(f"  Verification impossible : {erreurs}")
        statut_global  = "echec"
        resultats_mots = {mk: False for mk in equipement["mots_cles"]}
    else:
        resultats_mots = {mot: mot in sortie for mot in equipement["mots_cles"]}
        succes_global  = all(resultats_mots.values())
        statut_global  = "succes" if succes_global else "echec"

        print()
        for mot, trouve in resultats_mots.items():
            symbole = "[OK]" if trouve else "[ABSENT]"
            print(f"  {symbole}  '{mot}'")
        print()

        if statut_global == "succes":
            print("  Resultat global : VERIFICATION REUSSIE [OK]")
        else:
            print("  Resultat global : VERIFICATION ECHOUEE [ERREUR] (mot-cle absent)")

    # ── Rollback automatique si la vérification a échoué ──────────────────
    note_rollback = ""
    if statut_global == "echec" and chemin_backup:
        print(f"\n  [ROLLBACK] Verification echouee - restauration du backup...")
        rollback_ok = utils.restaurer_backup(equipement, chemin_backup, timeout=config.TIMEOUT_SSH)

        if rollback_ok:
            print(f"  [ROLLBACK] Restauration OK - re-verification en cours...")
            # Re-vérification après rollback
            try:
                resultat2 = subprocess.run(
                    ["ssh", "-o", "StrictHostKeyChecking=no", "-o", "MACs=hmac-sha1", f"{utilisateur}@{ip}"],
                    input=commande,
                    capture_output=True,
                    text=True,
                    timeout=config.TIMEOUT_SSH,
                )
                sortie2 = resultat2.stdout
                resultats2 = {mot: mot in sortie2 for mot in equipement["mots_cles"]}
                re_verif_ok = all(resultats2.values())
                if re_verif_ok:
                    note_rollback = f"Rollback REUSSI depuis {os.path.basename(chemin_backup)} - config restauree."
                    print(f"  [ROLLBACK] Re-verification : REUSSIE [OK]")
                else:
                    note_rollback = f"Rollback effectue depuis {os.path.basename(chemin_backup)} mais re-verification echouee."
                    print(f"  [ROLLBACK] Re-verification : ECHOUEE [ERREUR]")
            except Exception as e:
                note_rollback = f"Rollback effectue mais re-verification impossible : {e}"
                print(f"  [ROLLBACK] Re-verification impossible : {e}")
        else:
            note_rollback = "Rollback ECHOUE - intervention manuelle requise."
            print(f"  [ROLLBACK] Echec de la restauration - intervention manuelle requise.")

    elif statut_global == "echec" and not chemin_backup:
        note_rollback = "Verification echouee - aucun backup disponible pour rollback."
        print(f"  [AVERTISSEMENT] Aucun backup disponible - rollback impossible.")

    # ── Log XML ────────────────────────────────────────────────────────────
    detail_mots = "\n".join(
        f"{mk}: {'OK' if trouve else 'ABSENT'}"
        for mk, trouve in resultats_mots.items()
    )
    sortie_complete = (sortie or "") + "\n\n--- Resultats mots-cles ---\n" + detail_mots
    if note_rollback:
        sortie_complete += f"\n\n--- Rollback ---\n{note_rollback}"

    log = {
        "horodatage":      horodatage,
        "equipement":      equipement["nom"],
        "ip":              ip,
        "type":            equipement["type"],
        "statut":          statut_global,
        "nb_commandes":    1,
        "commandes":       [equipement["commande_verif"]],
        "sortie":          sortie_complete,
        "erreurs":         erreurs,
        "mode_simulation": False,
    }

    nom_fichier_log = utils.creer_nom_fichier_log(equipement["nom"], type_log="verif")
    chemin_log      = os.path.join(config.DOSSIER_LOGS, nom_fichier_log)
    utils.sauvegarder_log_xml(log, chemin_log)


# ─────────────────────────────────────────────
# Point d'entrée
# ─────────────────────────────────────────────

def main():
    print("=" * 46)
    print("   Verification Post-Deploiement Reseau")
    print("                verifier.py")
    print("=" * 46)

    os.makedirs(config.DOSSIER_LOGS, exist_ok=True)

    if len(sys.argv) > 1:
        chemin_xml = sys.argv[1]
        if not os.path.isfile(chemin_xml):
            print(f"[ERREUR] Fichier introuvable : {chemin_xml}")
            sys.exit(1)
        verifier_equipement(chemin_xml)
    else:
        fichiers = utils.lister_configs(config.DOSSIER_CONFIGS)
        if not fichiers:
            print("[ERREUR] Aucun fichier de configuration trouve dans configs/")
            sys.exit(1)
        print(f"\n--- Verification de {len(fichiers)} equipement(s) ---")
        for chemin_xml in fichiers:
            verifier_equipement(chemin_xml)

    print(f"\n--- Verification terminee ---")


if __name__ == "__main__":
    main()
