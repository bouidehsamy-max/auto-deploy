"""
deployer_reseau.py — Configuration réseau interactive pour MikroTik

L'utilisateur répond à des questions dans le terminal.
Le script génère les commandes RouterOS, sauvegarde le plan XML, et déploie via SSH.
"""

import os
import sys
import ipaddress
import subprocess
import datetime
import xml.etree.ElementTree as ET
import webbrowser

import config
import utils
from deploy import ping


# ─────────────────────────────────────────────
# Couleurs ANSI
# ─────────────────────────────────────────────

VERT    = "\033[32m"
ROUGE   = "\033[31m"
JAUNE   = "\033[33m"
BLEU    = "\033[36m"
GRAS    = "\033[1m"
RESET   = "\033[0m"

def ok(texte):    return f"{VERT}[OK]{RESET} {texte}"
def err(texte):   return f"{ROUGE}[ERREUR]{RESET} {texte}"
def warn(texte):  return f"{JAUNE}[!]{RESET} {texte}"
def titre(texte): return f"{GRAS}{texte}{RESET}"


# ─────────────────────────────────────────────
# Saisie avec validation
# ─────────────────────────────────────────────

def demander(invite, validateur=None, aide=""):
    """
    Pose une question et boucle jusqu'à ce que la réponse soit valide.
    validateur : fonction(str) -> (bool, str_erreur)
    """
    while True:
        valeur = input(f"  {invite}").strip()
        if not valeur:
            print(f"  {ROUGE}Saisie vide. Recommencez.{RESET}")
            continue
        if validateur:
            ok_val, msg_err = validateur(valeur)
            if not ok_val:
                print(f"  {ROUGE}{msg_err}{RESET}")
                if aide:
                    print(f"  {JAUNE}Aide : {aide}{RESET}")
                continue
        return valeur


def demander_oui_non(invite):
    """Retourne True pour oui, False pour non."""
    while True:
        rep = input(f"  {invite}").strip().lower()
        if rep in ("oui", "o", "yes", "y"):
            return True
        if rep in ("non", "n", "no"):
            return False
        print(f"  {ROUGE}Répondez par oui ou non.{RESET}")


def valider_ip_cidr(valeur):
    """Valide une adresse IP avec masque : 192.168.10.1/24"""
    try:
        ipaddress.ip_interface(valeur)
        if "/" not in valeur:
            return False, "Le masque est obligatoire. Exemple : 192.168.10.1/24"
        return True, ""
    except ValueError:
        return False, f"Adresse IP invalide. Exemple : 192.168.10.1/24"


def valider_ip_simple(valeur):
    """Valide une IP sans masque : 192.168.10.1"""
    try:
        ipaddress.ip_address(valeur)
        return True, ""
    except ValueError:
        return False, f"Adresse IP invalide. Exemple : 192.168.88.1"


def valider_interface(valeur):
    """Valide un nom d'interface MikroTik."""
    prefixes = ("ether", "bridge", "wlan", "vlan", "lo", "sfp", "bond")
    if any(valeur.startswith(p) for p in prefixes):
        return True, ""
    return False, f"Nom d'interface invalide. Doit commencer par : {', '.join(prefixes)}"


def valider_bail(valeur):
    """Valide le format HH:MM:SS."""
    parties = valeur.split(":")
    if len(parties) == 3:
        try:
            h, m, s = int(parties[0]), int(parties[1]), int(parties[2])
            if 0 <= h <= 99 and 0 <= m <= 59 and 0 <= s <= 59:
                return True, ""
        except ValueError:
            pass
    return False, "Format invalide. Exemple : 01:00:00 ou 00:30:00"


def valider_destination(valeur):
    """Valide une adresse réseau destination de route : 0.0.0.0/0, 10.0.0.0/8…"""
    try:
        ipaddress.ip_network(valeur, strict=False)
        if "/" not in valeur:
            return False, "Le masque est obligatoire. Exemple : 0.0.0.0/0"
        return True, ""
    except ValueError:
        return False, "Destination invalide. Exemple : 0.0.0.0/0 ou 10.0.0.0/8"


# ─────────────────────────────────────────────
# Collecte interactive des données
# ─────────────────────────────────────────────

def saisir_connexion():
    """Demande l'IP et l'utilisateur SSH."""
    print(f"\n{BLEU}  Connexion a l'equipement{RESET}")
    print("  " + "─" * 30)
    ip          = demander("IP du MikroTik : ", valider_ip_simple, "Exemple : 192.168.88.1")
    utilisateur = demander("Utilisateur SSH (defaut : admin) : ") or "admin"
    return ip, utilisateur


def saisir_interfaces(interfaces_existantes=None):
    """Collecte les interfaces IP à configurer."""
    interfaces = interfaces_existantes or []

    print(f"\n{GRAS}{'═' * 44}{RESET}")
    print(f"{GRAS}  CONFIGURATION DES INTERFACES{RESET}")
    print(f"{GRAS}{'═' * 44}{RESET}")

    if not demander_oui_non("Voulez-vous configurer des interfaces IP ? (oui/non) : "):
        return interfaces

    while True:
        n = len(interfaces) + 1
        print(f"\n  Interface n°{n}")
        print("  " + "─" * 15)
        nom     = demander("Nom de l'interface (ex: ether2) : ", valider_interface)
        adresse = demander("Adresse IP avec masque (ex: 192.168.10.1/24) : ", valider_ip_cidr)
        desc    = input("  Description (optionnel) : ").strip()
        interfaces.append({"nom": nom, "adresse": adresse, "commentaire": desc})
        print(f"  {VERT}Interface ajoutee : {nom} — {adresse}{RESET}")

        if not demander_oui_non("\n  Ajouter une autre interface ? (oui/non) : "):
            break

    return interfaces


def saisir_dhcp(interfaces):
    """Collecte les serveurs DHCP à créer."""
    serveurs = []

    print(f"\n{GRAS}{'═' * 44}{RESET}")
    print(f"{GRAS}  CONFIGURATION DHCP{RESET}")
    print(f"{GRAS}{'═' * 44}{RESET}")

    if not interfaces:
        print(f"  {JAUNE}Aucune interface configuree — DHCP ignore.{RESET}")
        return serveurs

    if not demander_oui_non("Voulez-vous configurer un serveur DHCP ? (oui/non) : "):
        return serveurs

    noms_interfaces = [i["nom"] for i in interfaces]

    while True:
        n = len(serveurs) + 1
        print(f"\n  Pool DHCP n°{n}")
        print("  " + "─" * 15)

        # Choix de l'interface
        if len(noms_interfaces) == 1:
            iface_choisie = noms_interfaces[0]
            print(f"  Interface : {iface_choisie} (seule disponible)")
        else:
            liste = ", ".join(noms_interfaces)
            def valider_iface_dhcp(v):
                if v in noms_interfaces:
                    return True, ""
                return False, f"Interface inconnue. Choisissez parmi : {liste}"
            iface_choisie = demander(f"Sur quelle interface ? ({liste}) : ", valider_iface_dhcp)

        # Trouver le sous-réseau de l'interface choisie
        adresse_iface = next(i["adresse"] for i in interfaces if i["nom"] == iface_choisie)
        reseau_iface  = ipaddress.ip_interface(adresse_iface).network

        def valider_ip_pool(v):
            ok_v, msg = valider_ip_simple(v)
            if not ok_v:
                return False, msg
            if ipaddress.ip_address(v) not in reseau_iface:
                return False, f"L'IP doit etre dans le reseau {reseau_iface}"
            return True, ""

        debut = demander(f"Debut de plage (reseau : {reseau_iface}) : ", valider_ip_pool)

        def valider_fin_pool(v):
            ok_v, msg = valider_ip_pool(v)
            if not ok_v:
                return False, msg
            if ipaddress.ip_address(v) <= ipaddress.ip_address(debut):
                return False, f"La fin doit etre superieure au debut ({debut})"
            return True, ""

        fin      = demander("Fin de plage : ", valider_fin_pool)
        gateway  = demander("Passerelle : ", valider_ip_simple)

        dns1 = demander("Serveur DNS principal (ex: 8.8.8.8) : ", valider_ip_simple)
        dns_liste = [dns1]
        if demander_oui_non("Ajouter un 2e serveur DNS ? (oui/non) : "):
            dns2 = demander("2e serveur DNS : ", valider_ip_simple)
            dns_liste.append(dns2)

        bail = demander("Duree du bail (ex: 01:00:00) : ", valider_bail)

        nom_serveur = f"dhcp-{iface_choisie}"
        serveurs.append({
            "nom":        nom_serveur,
            "interface":  iface_choisie,
            "pool_debut": debut,
            "pool_fin":   fin,
            "gateway":    gateway,
            "dns":        ",".join(dns_liste),
            "lease_time": bail,
        })
        print(f"  {VERT}DHCP ajoute : {nom_serveur} ({debut} -> {fin}){RESET}")

        if not demander_oui_non("\n  Ajouter un autre pool DHCP ? (oui/non) : "):
            break

    return serveurs


def saisir_dns():
    """Collecte la configuration DNS (upstream + entrées statiques)."""
    dns_config = {"serveurs": "", "requetes_distantes": "yes", "statiques": []}

    print(f"\n{GRAS}{'═' * 44}{RESET}")
    print(f"{GRAS}  CONFIGURATION DNS{RESET}")
    print(f"{GRAS}{'═' * 44}{RESET}")

    # DNS upstream
    dns1 = demander("Serveur DNS upstream principal (ex: 8.8.8.8) : ", valider_ip_simple)
    dns_liste = [dns1]
    if demander_oui_non("Ajouter un 2e DNS upstream ? (oui/non) : "):
        dns2 = demander("2e DNS upstream : ", valider_ip_simple)
        dns_liste.append(dns2)
    dns_config["serveurs"] = ",".join(dns_liste)

    # Entrées statiques
    if demander_oui_non("Voulez-vous ajouter des entrees DNS statiques ? (oui/non) : "):
        while True:
            n = len(dns_config["statiques"]) + 1
            print(f"\n  Entree DNS n°{n}")
            print("  " + "─" * 16)
            nom_dns = demander("Nom de domaine (ex: serveur-web.labo) : ")
            adr_dns = demander("Adresse IP : ", valider_ip_simple)
            dns_config["statiques"].append({"nom": nom_dns, "adresse": adr_dns})
            print(f"  {VERT}DNS statique ajoute : {nom_dns} -> {adr_dns}{RESET}")
            if not demander_oui_non("\n  Ajouter une autre entree ? (oui/non) : "):
                break

    return dns_config


def saisir_routes():
    """Collecte les routes statiques."""
    routes = []

    print(f"\n{GRAS}{'═' * 44}{RESET}")
    print(f"{GRAS}  ROUTES STATIQUES{RESET}")
    print(f"{GRAS}{'═' * 44}{RESET}")

    if not demander_oui_non("Voulez-vous ajouter des routes statiques ? (oui/non) : "):
        return routes

    while True:
        n = len(routes) + 1
        print(f"\n  Route n°{n}")
        print("  " + "─" * 10)
        dest    = demander("Destination (ex: 0.0.0.0/0) : ", valider_destination)
        gw      = demander("Passerelle : ", valider_ip_simple)
        comment = input("  Commentaire (optionnel) : ").strip()
        routes.append({"destination": dest, "gateway": gw, "commentaire": comment})
        print(f"  {VERT}Route ajoutee : {dest} via {gw}{RESET}")
        if not demander_oui_non("\n  Ajouter une autre route ? (oui/non) : "):
            break

    return routes


# ─────────────────────────────────────────────
# Génération des commandes RouterOS
# ─────────────────────────────────────────────

def generer_commandes(plan):
    """Traduit le plan réseau en liste de commandes RouterOS (sans les séparateurs #)."""
    commandes = []

    for iface in plan.get("interfaces", []):
        cmd = f'/ip address add address={iface["adresse"]} interface={iface["nom"]}'
        if iface.get("commentaire"):
            cmd += f' comment="{iface["commentaire"]}"'
        commandes.append(cmd)

    for srv in plan.get("dhcp", []):
        adresse_gw_cidr = srv["gateway"] + "/24"
        for iface in plan.get("interfaces", []):
            if iface["nom"] == srv["interface"]:
                prefixe = iface["adresse"].split("/")[1]
                adresse_gw_cidr = srv["gateway"] + "/" + prefixe
                break
        reseau   = str(ipaddress.ip_interface(adresse_gw_cidr).network)
        nom_pool = f"pool-{srv['interface']}"

        commandes.append(f'/ip pool add name={nom_pool} ranges={srv["pool_debut"]}-{srv["pool_fin"]}')
        commandes.append(f'/ip dhcp-server network add address={reseau} gateway={srv["gateway"]} dns-server={srv["dns"]}')
        commandes.append(f'/ip dhcp-server add name={srv["nom"]} interface={srv["interface"]} address-pool={nom_pool} lease-time={srv["lease_time"]} disabled=no')

    dns = plan.get("dns", {})
    if dns.get("serveurs"):
        commandes.append(f'/ip dns set servers={dns["serveurs"]} allow-remote-requests={dns.get("requetes_distantes", "yes")}')
    for entree in dns.get("statiques", []):
        commandes.append(f'/ip dns static add name={entree["nom"]} address={entree["adresse"]}')

    for route in plan.get("routes", []):
        cmd = f'/ip route add dst-address={route["destination"]} gateway={route["gateway"]}'
        if route.get("commentaire"):
            cmd += f' comment="{route["commentaire"]}"'
        commandes.append(cmd)

    return commandes


# ─────────────────────────────────────────────
# Sauvegarde / chargement XML du plan
# ─────────────────────────────────────────────

def sauvegarder_plan_xml(ip, utilisateur, plan):
    """
    Sauvegarde le plan dans configs/plan-reseau_YYYYMMDD_HHMMSS.xml
    Retourne le chemin du fichier créé.
    """
    os.makedirs(config.DOSSIER_CONFIGS, exist_ok=True)

    racine = ET.Element("plan_reseau")

    eq = ET.SubElement(racine, "equipement")
    ET.SubElement(eq, "ip").text          = ip
    ET.SubElement(eq, "utilisateur").text = utilisateur

    ifaces_elem = ET.SubElement(racine, "interfaces")
    for iface in plan.get("interfaces", []):
        e = ET.SubElement(ifaces_elem, "interface")
        ET.SubElement(e, "nom").text          = iface["nom"]
        ET.SubElement(e, "adresse").text      = iface["adresse"]
        ET.SubElement(e, "commentaire").text  = iface.get("commentaire", "")

    dhcp_elem = ET.SubElement(racine, "dhcp")
    for srv in plan.get("dhcp", []):
        s = ET.SubElement(dhcp_elem, "serveur")
        ET.SubElement(s, "nom").text        = srv["nom"]
        ET.SubElement(s, "interface").text  = srv["interface"]
        ET.SubElement(s, "pool_debut").text = srv["pool_debut"]
        ET.SubElement(s, "pool_fin").text   = srv["pool_fin"]
        ET.SubElement(s, "gateway").text    = srv["gateway"]
        ET.SubElement(s, "dns").text        = srv["dns"]
        ET.SubElement(s, "lease_time").text = srv["lease_time"]

    dns = plan.get("dns", {})
    dns_elem = ET.SubElement(racine, "dns")
    ET.SubElement(dns_elem, "serveurs").text            = dns.get("serveurs", "")
    ET.SubElement(dns_elem, "requetes_distantes").text  = dns.get("requetes_distantes", "yes")
    statiques_elem = ET.SubElement(dns_elem, "entrees_statiques")
    for e in dns.get("statiques", []):
        entree = ET.SubElement(statiques_elem, "entree")
        ET.SubElement(entree, "nom").text     = e["nom"]
        ET.SubElement(entree, "adresse").text = e["adresse"]

    routes_elem = ET.SubElement(racine, "routes")
    for r in plan.get("routes", []):
        route = ET.SubElement(routes_elem, "route")
        ET.SubElement(route, "destination").text = r["destination"]
        ET.SubElement(route, "gateway").text     = r["gateway"]
        ET.SubElement(route, "commentaire").text = r.get("commentaire", "")

    arbre = ET.ElementTree(racine)
    ET.indent(arbre, space="    ")

    horodatage = datetime.datetime.now().strftime("%Y%m%d_%H%M%S")
    nom_fichier = f"plan-reseau_{horodatage}.xml"
    chemin = os.path.join(config.DOSSIER_CONFIGS, nom_fichier)

    with open(chemin, "w", encoding="utf-8") as f:
        f.write('<?xml version="1.0" encoding="UTF-8"?>\n')
        arbre.write(f, encoding="unicode", xml_declaration=False)

    return chemin


def charger_plan_xml(chemin):
    """
    Charge un plan XML sauvegardé et retourne (ip, utilisateur, plan).
    Retourne (None, None, None) en cas d'erreur.
    """
    try:
        arbre  = ET.parse(chemin)
        racine = arbre.getroot()
    except (ET.ParseError, OSError) as e:
        print(err(f"Impossible de lire le fichier : {e}"))
        return None, None, None

    eq          = racine.find("equipement")
    ip          = eq.findtext("ip", default="").strip() if eq is not None else ""
    utilisateur = eq.findtext("utilisateur", default="admin").strip() if eq is not None else "admin"

    interfaces = []
    for iface in racine.findall("interfaces/interface"):
        interfaces.append({
            "nom":         iface.findtext("nom",          default="").strip(),
            "adresse":     iface.findtext("adresse",      default="").strip(),
            "commentaire": iface.findtext("commentaire",  default="").strip(),
        })

    serveurs_dhcp = []
    for srv in racine.findall("dhcp/serveur"):
        serveurs_dhcp.append({
            "nom":        srv.findtext("nom",        default="").strip(),
            "interface":  srv.findtext("interface",  default="").strip(),
            "pool_debut": srv.findtext("pool_debut", default="").strip(),
            "pool_fin":   srv.findtext("pool_fin",   default="").strip(),
            "gateway":    srv.findtext("gateway",    default="").strip(),
            "dns":        srv.findtext("dns",        default="8.8.8.8").strip(),
            "lease_time": srv.findtext("lease_time", default="01:00:00").strip(),
        })

    dns_elem   = racine.find("dns")
    dns_config = {"serveurs": "8.8.8.8", "requetes_distantes": "yes", "statiques": []}
    if dns_elem is not None:
        dns_config["serveurs"]          = dns_elem.findtext("serveurs", default="8.8.8.8").strip()
        dns_config["requetes_distantes"]= dns_elem.findtext("requetes_distantes", default="yes").strip()
        for e in dns_elem.findall("entrees_statiques/entree"):
            dns_config["statiques"].append({
                "nom":     e.findtext("nom",     default="").strip(),
                "adresse": e.findtext("adresse", default="").strip(),
            })

    routes = []
    for r in racine.findall("routes/route"):
        routes.append({
            "destination": r.findtext("destination", default="").strip(),
            "gateway":     r.findtext("gateway",     default="").strip(),
            "commentaire": r.findtext("commentaire", default="").strip(),
        })

    plan = {"interfaces": interfaces, "dhcp": serveurs_dhcp, "dns": dns_config, "routes": routes}
    return ip, utilisateur, plan


def lister_plans_existants():
    """Retourne la liste des fichiers plan-reseau_*.xml dans configs/."""
    if not os.path.isdir(config.DOSSIER_CONFIGS):
        return []
    return sorted([
        os.path.join(config.DOSSIER_CONFIGS, f)
        for f in os.listdir(config.DOSSIER_CONFIGS)
        if f.startswith("plan-reseau_") and f.endswith(".xml")
    ], reverse=True)


# ─────────────────────────────────────────────
# Récapitulatif + déploiement SSH
# ─────────────────────────────────────────────

def afficher_recap(ip, commandes):
    """Affiche le récapitulatif numéroté des commandes avant envoi."""
    print(f"\n{GRAS}{'═' * 52}{RESET}")
    print(f"{GRAS}  RECAPITULATIF — Commandes qui seront envoyees{RESET}")
    print(f"{GRAS}{'═' * 52}{RESET}\n")
    for i, cmd in enumerate(commandes, 1):
        print(f"  {BLEU}{i:2}.{RESET} {cmd}")
    print()


def deployer_ssh(ip, utilisateur, commandes):
    """
    Envoie toutes les commandes en une seule session SSH.
    Retourne (succes, sortie, erreurs).
    """
    texte = "\n".join(commandes) + "\n"
    try:
        resultat = subprocess.run(
            ["ssh", "-o", "StrictHostKeyChecking=no", "-o", "MACs=hmac-sha1",
             f"{utilisateur}@{ip}"],
            input=texte,
            capture_output=True,
            text=True,
            timeout=config.TIMEOUT_SSH,
        )
        return resultat.returncode == 0, resultat.stdout.strip(), resultat.stderr.strip()
    except subprocess.TimeoutExpired:
        return False, "", f"Delai SSH depasse ({config.TIMEOUT_SSH}s)."
    except FileNotFoundError:
        return False, "", "Commande 'ssh' introuvable. Verifiez que OpenSSH est installe."
    except Exception as e:
        return False, "", str(e)


def verifier_plan_deploye(ip, utilisateur, plan):
    """
    Vérifie que les éléments du plan sont bien présents sur le MikroTik.
    Retourne (statut, sortie_combinee).
    """
    print(f"\n  Verification automatique...")
    sorties  = []
    tout_ok  = True

    verifs = []

    # Vérifier chaque interface
    for iface in plan.get("interfaces", []):
        ip_seule = iface["adresse"].split("/")[0]
        verifs.append((
            "/ip address print",
            f"Interface {iface['nom']} ({ip_seule})",
            ip_seule,
        ))

    # Vérifier chaque DHCP
    for srv in plan.get("dhcp", []):
        verifs.append((
            "/ip dhcp-server print",
            f"DHCP {srv['nom']}",
            srv["nom"],
        ))

    # Vérifier DNS statiques
    for e in plan.get("dns", {}).get("statiques", []):
        verifs.append((
            "/ip dns static print",
            f"DNS {e['nom']}",
            e["nom"],
        ))

    # Vérifier routes
    for r in plan.get("routes", []):
        gw = r["gateway"]
        verifs.append((
            "/ip route print",
            f"Route {r['destination']}",
            gw,
        ))

    for commande_verif, label, mot_cle in verifs:
        try:
            res = subprocess.run(
                ["ssh", "-o", "StrictHostKeyChecking=no", "-o", "MACs=hmac-sha1",
                 f"{utilisateur}@{ip}"],
                input=commande_verif + "\n",
                capture_output=True, text=True,
                timeout=config.TIMEOUT_SSH,
            )
            sortie = res.stdout
            if mot_cle in sortie:
                print(f"  {VERT}[OK]{RESET}  {label}")
                sorties.append(f"{label}: OK\n{sortie.strip()}")
            else:
                print(f"  {ROUGE}[ABSENT]{RESET}  {label}")
                sorties.append(f"{label}: ABSENT\n{sortie.strip()}")
                tout_ok = False
        except Exception as e:
            print(f"  {ROUGE}[ERREUR]{RESET}  {label} — {e}")
            sorties.append(f"{label}: ERREUR — {e}")
            tout_ok = False

    return ("succes" if tout_ok else "echec"), "\n\n".join(sorties)


# ─────────────────────────────────────────────
# Flux principal
# ─────────────────────────────────────────────

def nouvelle_configuration():
    """Flux interactif complet : saisie → validation → génération → déploiement."""

    # 1. Connexion
    ip, utilisateur = saisir_connexion()

    # 2. Ping
    print(f"\n  Ping de {ip}...", end=" ", flush=True)
    if ping(ip):
        print(f"{VERT}Joignable{RESET}")
    else:
        print(f"{ROUGE}Injoignable{RESET}")
        if not demander_oui_non("  L'equipement ne repond pas. Continuer quand meme ? (oui/non) : "):
            return

    # 3. Saisie des sections
    interfaces = saisir_interfaces()
    dhcp       = saisir_dhcp(interfaces)
    dns        = saisir_dns()
    routes     = saisir_routes()

    plan = {"interfaces": interfaces, "dhcp": dhcp, "dns": dns, "routes": routes}

    # 4. Génération des commandes
    commandes = generer_commandes(plan)
    if not commandes:
        print(f"\n  {JAUNE}Aucune commande a envoyer. Verifiez vos saisies.{RESET}")
        return

    # 5. Récapitulatif + confirmation
    afficher_recap(ip, commandes)

    if not demander_oui_non(f"  Deployer ces {len(commandes)} commandes sur {ip} ? (oui/non) : "):
        print(f"\n  {JAUNE}Deploiement annule.{RESET}")
        return

    # 6. Sauvegarde du plan XML
    chemin_xml = sauvegarder_plan_xml(ip, utilisateur, plan)
    print(f"\n  {VERT}Plan sauvegarde :{RESET} {os.path.basename(chemin_xml)}")

    _executer_deploiement(ip, utilisateur, plan, commandes)


def charger_configuration_existante():
    """Charge un plan XML sauvegardé, affiche les commandes, et déploie."""
    plans = lister_plans_existants()
    if not plans:
        print(f"\n  {JAUNE}Aucun plan sauvegarde trouve dans configs/.{RESET}")
        return

    print(f"\n  Plans disponibles :")
    for i, chemin in enumerate(plans, 1):
        nom = os.path.basename(chemin)
        # Lire l'IP depuis le XML pour l'afficher
        try:
            arbre = ET.parse(chemin)
            eq = arbre.getroot().find("equipement")
            ip_plan = eq.findtext("ip", default="?") if eq is not None else "?"
        except Exception:
            ip_plan = "?"
        print(f"    [{i}] {nom}  (IP: {ip_plan})")
    print()

    while True:
        choix = input("  Votre choix : ").strip()
        try:
            index = int(choix) - 1
            if 0 <= index < len(plans):
                chemin_choisi = plans[index]
                break
        except ValueError:
            pass
        print(f"  {ROUGE}Choix invalide.{RESET}")

    ip, utilisateur, plan = charger_plan_xml(chemin_choisi)
    if ip is None:
        return

    print(f"\n  {VERT}Plan charge :{RESET} {os.path.basename(chemin_choisi)}")
    print(f"  Equipement cible : {ip}  (utilisateur : {utilisateur})")

    commandes = generer_commandes(plan)
    if not commandes:
        print(f"  {JAUNE}Aucune commande dans ce plan.{RESET}")
        return

    afficher_recap(ip, commandes)

    if not demander_oui_non(f"  Deployer ces {len(commandes)} commandes sur {ip} ? (oui/non) : "):
        print(f"\n  {JAUNE}Deploiement annule.{RESET}")
        return

    _executer_deploiement(ip, utilisateur, plan, commandes)


def _executer_deploiement(ip, utilisateur, plan, commandes):
    """Backup → SSH → vérification → log → rapport."""
    equipement = {
        "nom":         f"reseau-{ip.replace('.', '-')}",
        "ip":          ip,
        "type":        "routeur",
        "utilisateur": utilisateur,
    }

    # Backup
    chemin_backup = utils.faire_backup(equipement, config.DOSSIER_BACKUPS, timeout=config.TIMEOUT_SSH)
    if chemin_backup is None:
        print(f"  {JAUNE}Backup impossible — deploiement continue sans sauvegarde.{RESET}")

    # Déploiement SSH
    print(f"\n  Deploiement en cours sur {ip}...")
    succes, sortie, erreurs = deployer_ssh(ip, utilisateur, commandes)
    horodatage = utils.horodatage()

    if succes:
        print(f"  {VERT}Deploiement termine — {len(commandes)} commandes envoyees{RESET}")
    else:
        print(f"  {ROUGE}Deploiement echoue{RESET}")
        if erreurs:
            print(f"  Erreur : {erreurs}")
        if chemin_backup:
            print(f"\n  {JAUNE}[ROLLBACK] Restauration du backup...{RESET}")
            utils.restaurer_backup(equipement, chemin_backup, timeout=config.TIMEOUT_SSH)

    # Vérification
    statut_verif = "echec"
    sortie_verif = ""
    if succes:
        statut_verif, sortie_verif = verifier_plan_deploye(ip, utilisateur, plan)

    # Note backup dans le log
    note_backup   = f"Backup : {chemin_backup}" if chemin_backup else "Backup : aucun"
    sortie_finale = (sortie + "\n\n" if sortie else "") + sortie_verif + f"\n\n--- {note_backup} ---"
    statut_final  = "succes" if (succes and statut_verif == "succes") else "echec"

    # Log XML
    os.makedirs(config.DOSSIER_LOGS, exist_ok=True)
    utils.sauvegarder_log_xml(
        {
            "horodatage":      horodatage,
            "equipement":      equipement["nom"],
            "ip":              ip,
            "type":            equipement["type"],
            "statut":          statut_final,
            "nb_commandes":    len(commandes),
            "commandes":       commandes,
            "sortie":          sortie_finale,
            "erreurs":         erreurs,
            "mode_simulation": False,
        },
        os.path.join(
            config.DOSSIER_LOGS,
            utils.creer_nom_fichier_log(equipement["nom"], type_log="reseau"),
        ),
    )

    # Rapport HTML
    print()
    import generer_rapport
    chemin_rapport = generer_rapport.main()
    if chemin_rapport and os.path.isfile(chemin_rapport):
        print(f"\n  Ouverture du rapport dans le navigateur...")
        webbrowser.open(f"file:///{chemin_rapport.replace(os.sep, '/')}")


# ─────────────────────────────────────────────
# Point d'entrée
# ─────────────────────────────────────────────

def main():
    print(f"\n{GRAS}{'╔' + '═' * 44 + '╗'}{RESET}")
    print(f"{GRAS}║{'AUTO-DEPLOY — Configuration Reseau':^44}║{RESET}")
    print(f"{GRAS}{'╚' + '═' * 44 + '╝'}{RESET}")

    os.makedirs(config.DOSSIER_LOGS, exist_ok=True)

    plans_existants = lister_plans_existants()

    print()
    print("    [1] Nouvelle configuration")
    if plans_existants:
        print(f"    [2] Charger une configuration existante  ({len(plans_existants)} disponible(s))")
    print("    [q] Quitter")
    print()

    while True:
        choix = input("  Votre choix : ").strip().lower()
        if choix == "1":
            nouvelle_configuration()
            break
        if choix == "2" and plans_existants:
            charger_configuration_existante()
            break
        if choix == "q":
            print(f"\n  Au revoir.")
            sys.exit(0)
        print(f"  {ROUGE}Choix invalide.{RESET}")


if __name__ == "__main__":
    main()
