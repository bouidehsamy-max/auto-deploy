"""
planifier.py — Menu de déploiement : maintenant ou à une heure choisie

Usage :
    python planifier.py
"""

import os
import sys
import time
import datetime
import xml.etree.ElementTree as ET
import webbrowser

import config
import utils
import deploy
import verifier
import generer_rapport


INTERVALLE_BOUCLE = 15  # secondes entre chaque vérification de l'heure


# ─────────────────────────────────────────────
# Chargement des configs disponibles
# ─────────────────────────────────────────────

def choisir_equipements():
    """
    Affiche la liste des configs XML et laisse l'utilisateur choisir
    un équipement précis ou tous.
    Retourne une liste de chemins XML.
    """
    fichiers = utils.lister_configs(config.DOSSIER_CONFIGS)
    if not fichiers:
        print("[ERREUR] Aucun fichier XML trouve dans configs/")
        sys.exit(1)

    print("\n  Equipements disponibles :")
    for i, chemin in enumerate(fichiers, start=1):
        print(f"    [{i}] {os.path.basename(chemin)}")
    print(f"    [tous] Tous les equipements")
    print()

    while True:
        choix = input("  Votre choix : ").strip().lower()
        if choix == "tous":
            return fichiers
        try:
            index = int(choix) - 1
            if 0 <= index < len(fichiers):
                return [fichiers[index]]
        except ValueError:
            pass
        print("  [ERREUR] Choix invalide, recommencez.")


# ─────────────────────────────────────────────
# Saisie de la date/heure de planification
# ─────────────────────────────────────────────

def saisir_date_heure():
    """
    Demande à l'utilisateur de saisir une date et une heure.
    Retourne un objet datetime.
    """
    maintenant = datetime.datetime.now()
    print(f"\n  Heure actuelle : {maintenant.strftime('%Y-%m-%d %H:%M:%S')}")
    print("  Format attendu : YYYY-MM-DD HH:MM  (ex: 2026-06-15 14:30)")
    print("  Appuyez Entree pour utiliser aujourd'hui avec une heure personnalisee.")
    print()

    while True:
        saisie = input("  Date et heure : ").strip()
        if not saisie:
            continue

        # Accepte aussi le format court HH:MM (date = aujourd'hui)
        if len(saisie) == 5 and ":" in saisie:
            saisie = maintenant.strftime("%Y-%m-%d") + " " + saisie

        try:
            dt = datetime.datetime.strptime(saisie, "%Y-%m-%d %H:%M")
            if dt <= maintenant:
                print("  [ERREUR] L'heure est deja passee. Saisissez une heure future.")
                continue
            return dt
        except ValueError:
            print("  [ERREUR] Format invalide. Exemple : 2026-06-15 14:30  ou  14:30")


# ─────────────────────────────────────────────
# Exécution d'un déploiement complet
# ─────────────────────────────────────────────

def executer_deploiement(selection, label=""):
    """Lance backup + deploy + verif + rollback + rapport + navigateur."""
    if label:
        print(f"\n{'=' * 50}")
        print(f"  {label}")
        print(f"{'=' * 50}")

    os.makedirs(config.DOSSIER_LOGS, exist_ok=True)

    backups = {}
    for chemin_xml in selection:
        chemin_backup = deploy.deployer_equipement(chemin_xml)
        backups[chemin_xml] = chemin_backup

    print("\n--- Verification post-deploiement ---")
    for chemin_xml in selection:
        verifier.verifier_equipement(chemin_xml, chemin_backup=backups.get(chemin_xml))

    print()
    chemin_rapport = generer_rapport.main()

    if chemin_rapport and os.path.isfile(chemin_rapport):
        print(f"\nOuverture du rapport dans le navigateur...")
        webbrowser.open(f"file:///{chemin_rapport.replace(os.sep, '/')}")


# ─────────────────────────────────────────────
# Menu principal
# ─────────────────────────────────────────────

def main():
    print("=" * 50)
    print("   Auto-Deploiement de Configurations Reseau")
    print("              planifier.py")
    print("=" * 50)

    # Choix de l'équipement
    selection = choisir_equipements()
    noms = [os.path.basename(c) for c in selection]
    print(f"\n  Equipement(s) selectionne(s) : {', '.join(noms)}")

    # Choix : maintenant ou planifier
    print()
    print("  Que voulez-vous faire ?")
    print("    [1] Lancer maintenant")
    print("    [2] Planifier a une heure precise")
    print("    [q] Quitter")
    print()

    while True:
        choix = input("  Votre choix : ").strip().lower()
        if choix in ("1", "2", "q"):
            break
        print("  [ERREUR] Entrez 1, 2 ou q.")

    if choix == "q":
        print("\n  Au revoir.")
        sys.exit(0)

    # ── Lancer maintenant ──────────────────────────────────────────────────
    if choix == "1":
        executer_deploiement(
            selection,
            label=f"Deploiement immediat - {datetime.datetime.now().strftime('%Y-%m-%d %H:%M:%S')}",
        )

    # ── Planifier ─────────────────────────────────────────────────────────
    elif choix == "2":
        date_heure_cible = saisir_date_heure()
        delta = date_heure_cible - datetime.datetime.now()
        minutes = int(delta.total_seconds() // 60)
        secondes = int(delta.total_seconds() % 60)

        print()
        print(f"  Deploiement planifie le {date_heure_cible.strftime('%Y-%m-%d a %H:%M')}")
        print(f"  Attente : {minutes}min {secondes}s")
        print(f"  Equipement(s) : {', '.join(noms)}")
        print()
        print("  Ctrl+C pour annuler.")
        print()

        try:
            while True:
                maintenant = datetime.datetime.now()
                restant = (date_heure_cible - maintenant).total_seconds()

                if restant <= 0:
                    break

                # Affichage du compte à rebours
                h = int(restant // 3600)
                m = int((restant % 3600) // 60)
                s = int(restant % 60)
                if h > 0:
                    compte = f"{h}h {m:02d}min {s:02d}s"
                elif m > 0:
                    compte = f"{m}min {s:02d}s"
                else:
                    compte = f"{s}s"

                print(f"  Temps restant : {compte}   ", end="\r", flush=True)
                time.sleep(min(INTERVALLE_BOUCLE, max(1, restant - 1)))

            print()  # saut de ligne après le \r
            executer_deploiement(
                selection,
                label=f"Deploiement planifie - {date_heure_cible.strftime('%Y-%m-%d %H:%M')}",
            )

        except KeyboardInterrupt:
            print("\n\n  Deploiement annule par l'utilisateur.")
            sys.exit(0)


if __name__ == "__main__":
    main()
