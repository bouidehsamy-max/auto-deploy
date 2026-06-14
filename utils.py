"""
utils.py — Fonctions utilitaires partagées entre les scripts du projet
"""

import xml.etree.ElementTree as ET
import os
import datetime
import subprocess


def charger_equipement(fichier_xml):
    """
    Parse un fichier XML d'équipement et retourne un dictionnaire
    avec toutes les informations nécessaires au déploiement.

    Retourne None si le fichier est introuvable ou malformé.
    """
    if not os.path.isfile(fichier_xml):
        print(f"[ERREUR] Fichier introuvable : {fichier_xml}")
        return None

    try:
        arbre = ET.parse(fichier_xml)
        racine = arbre.getroot()

        # Lecture des champs de base
        nom         = racine.findtext("nom", default="").strip()
        ip          = racine.findtext("ip", default="").strip()
        type_eq     = racine.findtext("type", default="").strip()
        utilisateur = racine.findtext("utilisateur", default="").strip()
        description = racine.findtext("description", default="").strip()

        # Lecture des commandes triées par attribut "ordre"
        commandes = []
        for cmd in racine.findall("commandes/commande"):
            ordre = int(cmd.get("ordre", 0))
            texte = cmd.text.strip() if cmd.text else ""
            commandes.append((ordre, texte))
        commandes.sort(key=lambda x: x[0])
        liste_commandes = [texte for _, texte in commandes]

        # Lecture de la section vérification
        verif_elem       = racine.find("verification")
        commande_verif   = ""
        mots_cles        = []
        if verif_elem is not None:
            commande_verif = verif_elem.findtext("commande_verif", default="").strip()
            mots_cles = [
                mk.text.strip()
                for mk in verif_elem.findall("mot_cle_attendu")
                if mk.text
            ]

        return {
            "nom":            nom,
            "ip":             ip,
            "type":           type_eq,
            "utilisateur":    utilisateur,
            "description":    description,
            "commandes":      liste_commandes,
            "commande_verif": commande_verif,
            "mots_cles":      mots_cles,
        }

    except ET.ParseError as e:
        print(f"[ERREUR] Fichier XML malformé ({fichier_xml}) : {e}")
        return None


def horodatage():
    """Retourne la date et l'heure actuelles formatées lisiblement."""
    return datetime.datetime.now().strftime("%Y-%m-%d %H:%M:%S")


def horodatage_fichier():
    """Retourne un horodatage utilisable dans un nom de fichier (sans caractères spéciaux)."""
    return datetime.datetime.now().strftime("%Y%m%d_%H%M%S")


def creer_nom_fichier_log(nom_equipement, type_log="deploy"):
    """
    Génère un nom de fichier log unique avec la date et le nom de l'équipement.
    Exemple : deploy_Routeur-Labo_20260614_143022.xml
    """
    # Remplace les espaces par des tirets pour éviter les problèmes de chemin
    nom_propre = nom_equipement.replace(" ", "-")
    return f"{type_log}_{nom_propre}_{horodatage_fichier()}.xml"


def sauvegarder_log_xml(log_dict, chemin):
    """
    Écrit un dictionnaire de résultat de déploiement dans un fichier XML.

    Structure attendue de log_dict :
    {
        "horodatage":      str,
        "equipement":      str,
        "ip":              str,
        "type":            str,  (optionnel)
        "statut":          str,  ("succes" ou "echec")
        "nb_commandes":    int,
        "commandes":       list[str],
        "sortie":          str,
        "erreurs":         str,
        "mode_simulation": bool,
    }
    """
    try:
        racine = ET.Element("log_deploiement")

        ET.SubElement(racine, "horodatage").text   = log_dict.get("horodatage", "")
        ET.SubElement(racine, "equipement").text   = log_dict.get("equipement", "")
        ET.SubElement(racine, "ip").text           = log_dict.get("ip", "")
        ET.SubElement(racine, "type").text         = log_dict.get("type", "")
        ET.SubElement(racine, "statut").text       = log_dict.get("statut", "")
        ET.SubElement(racine, "nb_commandes").text = str(log_dict.get("nb_commandes", 0))
        ET.SubElement(racine, "simulation").text   = "oui" if log_dict.get("mode_simulation") else "non"

        # Liste des commandes exécutées
        cmds_elem = ET.SubElement(racine, "commandes_executees")
        for i, cmd in enumerate(log_dict.get("commandes", []), start=1):
            elem = ET.SubElement(cmds_elem, "commande")
            elem.set("ordre", str(i))
            elem.text = cmd

        ET.SubElement(racine, "sortie").text  = log_dict.get("sortie", "")
        ET.SubElement(racine, "erreurs").text = log_dict.get("erreurs", "")

        arbre = ET.ElementTree(racine)
        ET.indent(arbre, space="    ")  # indentation propre (Python 3.9+)

        with open(chemin, "w", encoding="utf-8") as f:
            f.write('<?xml version="1.0" encoding="UTF-8"?>\n')
            arbre.write(f, encoding="unicode", xml_declaration=False)

        print(f"[LOG] Fichier de log sauvegardé : {os.path.basename(chemin)}")

    except OSError as e:
        print(f"[ERREUR] Impossible d'écrire le log ({chemin}) : {e}")


def faire_backup(equipement, dossier_backups, timeout=30):
    """
    Se connecte au MikroTik via SSH et récupère la config complète via /export.
    Sauvegarde le résultat dans backups/nom-equipement_AAAAMMJJ_HHhMM.rsc
    Retourne le chemin du fichier backup, ou None si échec.
    """
    os.makedirs(dossier_backups, exist_ok=True)

    ip          = equipement["ip"]
    utilisateur = equipement["utilisateur"]
    nom_propre  = equipement["nom"].replace(" ", "-")

    # Nom du fichier : routeur-labo_20260614_10h30.rsc
    maintenant    = datetime.datetime.now()
    nom_fichier   = f"{nom_propre}_{maintenant.strftime('%Y%m%d_%Hh%M')}.rsc"
    chemin_backup = os.path.join(dossier_backups, nom_fichier)

    print(f"  Backup config {ip} -> backups/{nom_fichier}...", end=" ", flush=True)

    try:
        resultat = subprocess.run(
            ["ssh", "-o", "StrictHostKeyChecking=no", "-o", "MACs=hmac-sha1", f"{utilisateur}@{ip}"],
            input="/export\n",
            capture_output=True,
            text=True,
            timeout=timeout,
        )
        if resultat.returncode != 0 or not resultat.stdout.strip():
            print("ECHEC")
            print(f"  [AVERTISSEMENT] Backup impossible : {resultat.stderr.strip()}")
            return None

        with open(chemin_backup, "w", encoding="utf-8") as f:
            f.write(resultat.stdout)

        print("OK")
        return chemin_backup

    except subprocess.TimeoutExpired:
        print("ECHEC (timeout)")
        return None
    except Exception as e:
        print(f"ECHEC ({e})")
        return None


def restaurer_backup(equipement, chemin_backup, timeout=30):
    """
    Restaure une config MikroTik en renvoyant le contenu d'un fichier .rsc via SSH.
    Retourne True si succès, False sinon.
    """
    ip          = equipement["ip"]
    utilisateur = equipement["utilisateur"]

    print(f"  Rollback depuis {os.path.basename(chemin_backup)}...", end=" ", flush=True)

    try:
        with open(chemin_backup, "r", encoding="utf-8") as f:
            contenu = f.read()

        resultat = subprocess.run(
            ["ssh", "-o", "StrictHostKeyChecking=no", "-o", "MACs=hmac-sha1", f"{utilisateur}@{ip}"],
            input=contenu,
            capture_output=True,
            text=True,
            timeout=timeout,
        )
        if resultat.returncode == 0:
            print("OK")
            return True
        else:
            print("ECHEC")
            print(f"  [ERREUR] Rollback : {resultat.stderr.strip()}")
            return False

    except FileNotFoundError:
        print("ECHEC (fichier backup introuvable)")
        return False
    except subprocess.TimeoutExpired:
        print("ECHEC (timeout)")
        return False
    except Exception as e:
        print(f"ECHEC ({e})")
        return False


def lister_configs(dossier_configs):
    """
    Retourne la liste des fichiers XML présents dans le dossier configs/.
    Chaque élément est un chemin absolu vers le fichier.
    """
    if not os.path.isdir(dossier_configs):
        print(f"[ERREUR] Dossier de configs introuvable : {dossier_configs}")
        return []

    fichiers = [
        os.path.join(dossier_configs, f)
        for f in sorted(os.listdir(dossier_configs))
        if f.endswith(".xml")
    ]
    return fichiers
