"""
deploy.py — Script principal de déploiement des configurations réseau

Usage :
    python deploy.py
"""

import os
import sys
import time
import datetime
import subprocess
import webbrowser

import config
import utils


# ─────────────────────────────────────────────
# Ping
# ─────────────────────────────────────────────

def ping(ip):
    param = "-n" if sys.platform == "win32" else "-c"
    try:
        resultat = subprocess.run(
            ["ping", param, "1", "-w", "1000", ip],
            capture_output=True,
            timeout=5,
        )
        return resultat.returncode == 0
    except Exception:
        return False


# ─────────────────────────────────────────────
# Déploiement réel via SSH
# ─────────────────────────────────────────────

def deployer_equipement(chemin_xml):
    """
    ping -> backup -> SSH deploy -> log.
    Retourne le chemin du backup ou None.
    """
    equipement = utils.charger_equipement(chemin_xml)
    if equipement is None:
        return None

    utilisateur = equipement["utilisateur"]
    ip          = equipement["ip"]

    print(f"\n{'-' * 50}")
    print(f"  Equipement : {equipement['nom']}  ({equipement['type']})")
    print(f"  IP         : {ip}")
    print(f"  Commandes  : {len(equipement['commandes'])} a envoyer")
    print(f"{'-' * 50}")

    # Ping avant SSH
    print(f"  Ping {ip}...", end=" ", flush=True)
    if not ping(ip):
        print("ECHEC")
        print(f"  [ERREUR] Equipement injoignable. Deploiement annule.")
        log = {
            "horodatage":      utils.horodatage(),
            "equipement":      equipement["nom"],
            "ip":              ip,
            "type":            equipement["type"],
            "statut":          "echec",
            "nb_commandes":    len(equipement["commandes"]),
            "commandes":       equipement["commandes"],
            "sortie":          "",
            "erreurs":         f"Ping echoue - {ip} injoignable.",
            "mode_simulation": False,
        }
        nom_fichier_log = utils.creer_nom_fichier_log(equipement["nom"], type_log="deploy")
        utils.sauvegarder_log_xml(log, os.path.join(config.DOSSIER_LOGS, nom_fichier_log))
        return None
    print("OK")

    # Backup automatique avant déploiement
    chemin_backup = utils.faire_backup(equipement, config.DOSSIER_BACKUPS, timeout=config.TIMEOUT_SSH)
    if chemin_backup is None:
        print(f"  [AVERTISSEMENT] Backup impossible - deploiement continue sans sauvegarde.")

    print(f"  Connexion SSH a {utilisateur}@{ip}...")

    commandes_texte = "\n".join(equipement["commandes"]) + "\n"
    horodatage = utils.horodatage()

    try:
        resultat = subprocess.run(
            ["ssh", "-o", "StrictHostKeyChecking=no", "-o", "MACs=hmac-sha1", f"{utilisateur}@{ip}"],
            input=commandes_texte,
            capture_output=True,
            text=True,
            timeout=config.TIMEOUT_SSH,
        )
        succes  = resultat.returncode == 0
        sortie  = resultat.stdout.strip()
        erreurs = resultat.stderr.strip()

    except subprocess.TimeoutExpired:
        succes  = False
        sortie  = ""
        erreurs = f"Delai SSH depasse ({config.TIMEOUT_SSH}s) - equipement injoignable."
    except FileNotFoundError:
        succes  = False
        sortie  = ""
        erreurs = "Commande 'ssh' introuvable. Verifiez que OpenSSH est installe."
    except Exception as e:
        succes  = False
        sortie  = ""
        erreurs = f"Erreur inattendue : {e}"

    if succes:
        print(f"  Resultat : SUCCES [OK]")
    else:
        print(f"  Resultat : ECHEC [ERREUR]")
        if erreurs:
            print(f"  Erreur   : {erreurs}")

    note_backup = f"Backup : {chemin_backup}" if chemin_backup else "Backup : aucun"
    sortie_complete = sortie + (f"\n\n--- {note_backup} ---" if sortie else note_backup)

    log = {
        "horodatage":      horodatage,
        "equipement":      equipement["nom"],
        "ip":              ip,
        "type":            equipement["type"],
        "statut":          "succes" if succes else "echec",
        "nb_commandes":    len(equipement["commandes"]),
        "commandes":       equipement["commandes"],
        "sortie":          sortie_complete,
        "erreurs":         erreurs,
        "mode_simulation": False,
    }

    nom_fichier_log = utils.creer_nom_fichier_log(equipement["nom"], type_log="deploy")
    utils.sauvegarder_log_xml(log, os.path.join(config.DOSSIER_LOGS, nom_fichier_log))

    return chemin_backup


# ─────────────────────────────────────────────
# Lancement du déploiement complet (deploy + verif + rapport)
# ─────────────────────────────────────────────

def lancer_deploiement(selection):
    import verifier
    import generer_rapport

    print(f"\n--- Debut du deploiement ({len(selection)} equipement(s)) ---")
    backups = {}
    for chemin_xml in selection:
        backups[chemin_xml] = deployer_equipement(chemin_xml)
    print(f"\n--- Deploiement termine ---")

    print("\n--- Verification post-deploiement ---")
    for chemin_xml in selection:
        verifier.verifier_equipement(chemin_xml, chemin_backup=backups.get(chemin_xml))

    print()
    chemin_rapport = generer_rapport.main()

    if chemin_rapport and os.path.isfile(chemin_rapport):
        print(f"\nOuverture du rapport dans le navigateur...")
        webbrowser.open(f"file:///{chemin_rapport.replace(os.sep, '/')}")


# ─────────────────────────────────────────────
# Saisie de la date/heure de planification
# ─────────────────────────────────────────────

def saisir_date_heure():
    maintenant = datetime.datetime.now()
    print(f"\n  Heure actuelle : {maintenant.strftime('%Y-%m-%d %H:%M:%S')}")
    print("  Entrez l'heure souhaitee :")
    print("    - Format court  : HH:MM         (aujourd'hui)")
    print("    - Format complet: YYYY-MM-DD HH:MM  (autre jour)")
    print()

    while True:
        saisie = input("  Date et heure : ").strip()
        if not saisie:
            continue

        # Format court HH:MM → on complète avec la date d'aujourd'hui
        if len(saisie) == 5 and ":" in saisie:
            saisie = maintenant.strftime("%Y-%m-%d") + " " + saisie

        try:
            dt = datetime.datetime.strptime(saisie, "%Y-%m-%d %H:%M")
            if dt <= maintenant:
                print("  [ERREUR] Cette heure est deja passee. Entrez une heure future.")
                continue
            return dt
        except ValueError:
            print("  [ERREUR] Format invalide. Exemples : 14:30  ou  2026-06-15 14:30")


# ─────────────────────────────────────────────
# Menu de sélection des équipements
# ─────────────────────────────────────────────

def selectionner_equipements(fichiers_configs):
    print("\n=== Equipements disponibles ===")
    for i, chemin in enumerate(fichiers_configs, start=1):
        print(f"  [{i}] {os.path.basename(chemin)}")
    print("  [tous] Deployer tous les equipements")
    print("  [q]    Quitter")
    print()

    while True:
        choix = input("Votre choix : ").strip().lower()
        if choix == "q":
            return []
        if choix == "tous":
            return fichiers_configs
        try:
            index = int(choix) - 1
            if 0 <= index < len(fichiers_configs):
                return [fichiers_configs[index]]
        except ValueError:
            pass
        print(f"  [ERREUR] Choix invalide.")


# ─────────────────────────────────────────────
# Point d'entrée
# ─────────────────────────────────────────────

def main():
    print("=" * 50)
    print("   Auto-Deploiement de Configurations Reseau")
    print("                  deploy.py")
    print("=" * 50)

    os.makedirs(config.DOSSIER_LOGS, exist_ok=True)

    # ── Choix du mode de déploiement ──────────────────────────────────────
    print()
    print("  Mode de deploiement :")
    print("    [1] Deployer des commandes  (fichiers configs/)")
    print("    [2] Deployer un plan reseau (IP / DHCP / DNS / Routes)")
    print("    [3] Afficher la configuration actuelle d'un equipement")
    print("    [q] Quitter")
    print()

    while True:
        mode = input("  Votre choix : ").strip().lower()
        if mode in ("1", "2", "3", "q"):
            break
        print("  [ERREUR] Entrez 1, 2, 3 ou q.")

    if mode == "q":
        print("\n  Au revoir.")
        sys.exit(0)

    # ── Mode 2 : plan réseau → délégué à deployer_reseau.py ──────────────
    if mode == "2":
        import deployer_reseau
        deployer_reseau.main()
        return

    # ── Mode 3 : afficher config actuelle ────────────────────────────────
    if mode == "3":
        import afficher_config
        afficher_config.main()
        return

    # ── Mode 1 : commandes classiques ─────────────────────────────────────
    fichiers_configs = utils.lister_configs(config.DOSSIER_CONFIGS)
    if not fichiers_configs:
        print("[ERREUR] Aucun fichier XML trouve dans configs/. Arret.")
        sys.exit(1)

    # 1. Choix de l'équipement
    selection = selectionner_equipements(fichiers_configs)
    if not selection:
        print("\nAucun equipement selectionne. Au revoir.")
        sys.exit(0)

    noms = [os.path.basename(c) for c in selection]
    print(f"\n  Selectionne : {', '.join(noms)}")

    # 2. Lancer maintenant ou planifier ?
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

    # ── Maintenant ────────────────────────────────────────────────────────
    if choix == "1":
        lancer_deploiement(selection)

    # ── Planifier ─────────────────────────────────────────────────────────
    elif choix == "2":
        date_heure_cible = saisir_date_heure()
        delta   = date_heure_cible - datetime.datetime.now()
        minutes = int(delta.total_seconds() // 60)
        secondes = int(delta.total_seconds() % 60)

        print()
        print(f"  Deploiement planifie : {date_heure_cible.strftime('%Y-%m-%d a %H:%M')}")
        print(f"  Attente              : {minutes}min {secondes}s")
        print(f"  Equipement(s)        : {', '.join(noms)}")
        print()
        print("  Ctrl+C pour annuler.")

        try:
            while True:
                restant = (date_heure_cible - datetime.datetime.now()).total_seconds()
                if restant <= 0:
                    break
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
                time.sleep(min(15, max(1, restant - 1)))

            print()
            lancer_deploiement(selection)

        except KeyboardInterrupt:
            print("\n\n  Deploiement annule.")
            sys.exit(0)


if __name__ == "__main__":
    main()
