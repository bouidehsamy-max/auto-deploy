"""
afficher_config.py — Affichage de la configuration actuelle d'un MikroTik

Se connecte via SSH, récupère toutes les sections (interfaces, DHCP, DNS,
routes, système), parse le format terse RouterOS, et affiche proprement
dans le terminal. Propose l'export texte et le rapport HTML.
"""

import os
import sys
import re
import subprocess
import datetime
import webbrowser

import config
import utils
from deploy import ping


# ─────────────────────────────────────────────
# Couleurs ANSI
# ─────────────────────────────────────────────

VERT   = "\033[32m"
ROUGE  = "\033[31m"
JAUNE  = "\033[33m"
BLEU   = "\033[36m"
GRAS   = "\033[1m"
DIM    = "\033[2m"
RESET  = "\033[0m"


# ─────────────────────────────────────────────
# Helpers d'affichage
# ─────────────────────────────────────────────

def section(titre):
    print(f"\n{GRAS}{'═' * 46}{RESET}")
    print(f"{GRAS}  {titre}{RESET}")
    print(f"{GRAS}{'═' * 46}{RESET}\n")


def col(valeur, largeur, couleur=""):
    """Tronque ou complète une valeur pour qu'elle tienne dans largeur colonnes."""
    valeur = str(valeur) if valeur else "—"
    if len(valeur) > largeur:
        valeur = valeur[:largeur - 1] + "…"
    return f"{couleur}{valeur:<{largeur}}{RESET if couleur else ''}"


# ─────────────────────────────────────────────
# Connexion SSH
# ─────────────────────────────────────────────

def recuperer_section(ip, utilisateur, commande, timeout=30):
    """
    Se connecte en SSH et exécute une commande RouterOS.
    Retourne la sortie brute (str) ou None en cas d'erreur.
    """
    try:
        resultat = subprocess.run(
            ["ssh", "-o", "StrictHostKeyChecking=no", "-o", "MACs=hmac-sha1",
             f"{utilisateur}@{ip}"],
            input=commande + "\n",
            capture_output=True,
            text=True,
            timeout=timeout,
        )
        return resultat.stdout
    except subprocess.TimeoutExpired:
        print(f"  {ROUGE}[TIMEOUT]{RESET} {commande}")
        return ""
    except Exception as e:
        print(f"  {ROUGE}[ERREUR]{RESET} {e}")
        return ""


# ─────────────────────────────────────────────
# Parser du format terse MikroTik
# ─────────────────────────────────────────────

def parser_terse(sortie):
    """
    Parse la sortie d'une commande RouterOS en format terse.
    Chaque ligne devient un dictionnaire clé=valeur.
    Gère les flags (D=dynamic, X=disabled, I=invalid, etc.)

    Exemple d'entrée :
      0 X address=192.168.10.1/24 network=192.168.10.0 interface=ether2
      1   address=192.168.88.1/24 network=192.168.88.0 interface=ether1

    Retourne une liste de dicts, chacun avec une clé "_flags" et "_index".
    """
    entrees = []
    FLAGS_CONNUS = set("DXIBHCAS ")

    for ligne in sortie.splitlines():
        ligne = ligne.strip()
        if not ligne:
            continue

        # Extraire l'index et les flags en début de ligne
        # Format : "  0 DX cle=valeur ..."  ou  "  0    cle=valeur ..."
        match = re.match(r'^(\d+)\s+([A-Z ]*?)\s+((?:\S+=\S+|\S+="[^"]*").*)', ligne)
        if not match:
            # Ligne sans index (commandes /system resource print, /ip dns print…)
            entrees.append(_parser_kv(ligne, flags="", index=""))
            continue

        index  = match.group(1)
        flags  = match.group(2).strip()
        reste  = match.group(3)

        d = _parser_kv(reste, flags=flags, index=index)
        entrees.append(d)

    return [e for e in entrees if e]


def _parser_kv(texte, flags="", index=""):
    """
    Parse une chaîne de paires clé=valeur RouterOS.
    Gère les valeurs entre guillemets : comment="ma valeur"
    """
    d = {"_flags": flags, "_index": index}
    # Regex : clé=valeur  ou  clé="valeur avec espaces"
    for m in re.finditer(r'(\S+)=(?:"([^"]*?)"|(\S+))', texte):
        cle    = m.group(1)
        valeur = m.group(2) if m.group(2) is not None else m.group(3)
        d[cle] = valeur
    return d if len(d) > 2 else None


def parser_kv_simple(sortie):
    """
    Parse une sortie de type '/system resource print' ou '/ip dns print' :
    des lignes "  clé: valeur"
    Retourne un dict.
    """
    d = {}
    for ligne in sortie.splitlines():
        if ":" in ligne:
            parties = ligne.split(":", 1)
            cle    = parties[0].strip().lower().replace(" ", "-")
            valeur = parties[1].strip()
            d[cle] = valeur
    return d


# ─────────────────────────────────────────────
# Affichage des sections
# ─────────────────────────────────────────────

def afficher_interfaces(adresses, interfaces_raw):
    """Affiche le tableau des interfaces avec leurs adresses IP."""
    section("INTERFACES & ADRESSES IP")

    # Construire un index adresse par interface
    ip_par_iface = {}
    for a in adresses:
        iface = a.get("interface", "")
        if iface not in ip_par_iface:
            ip_par_iface[iface] = []
        ip_par_iface[iface].append(a.get("address", "—"))

    en_tete = f"  {'Interface':<16} {'Adresse':<22} {'Statut':<10} {'Flags'}"
    print(en_tete)
    print("  " + "─" * 58)

    if not interfaces_raw:
        # Afficher uniquement les interfaces depuis les adresses
        for iface, ips in ip_par_iface.items():
            for ip_addr in ips:
                print(f"  {col(iface,16)} {col(ip_addr,22)} {VERT}actif{RESET}")
        return

    for iface in interfaces_raw:
        nom    = iface.get("name", iface.get("default-name", "?"))
        flags  = iface.get("_flags", "")
        desac  = "X" in flags
        statut_txt = f"{ROUGE}desactive{RESET}" if desac else f"{VERT}actif{RESET}"

        ips = ip_par_iface.get(nom, ["—"])
        for i, ip_addr in enumerate(ips):
            if i == 0:
                print(f"  {col(nom,16)} {col(ip_addr,22)} {statut_txt:<20} {DIM}{flags}{RESET}")
            else:
                print(f"  {'':<16} {col(ip_addr,22)}")


def afficher_dhcp(serveurs, pools, leases, networks):
    """Affiche les serveurs DHCP, pools et baux actifs."""
    section("SERVEURS DHCP")

    if not serveurs:
        print(f"  {DIM}Aucun serveur DHCP configure.{RESET}")
    else:
        # Index des pools par nom
        pool_par_nom = {p.get("name", ""): p for p in pools}

        en_tete = f"  {'Nom':<20} {'Interface':<12} {'Pool':<18} {'Plage':<34} {'Bail'}"
        print(en_tete)
        print("  " + "─" * 85)

        for srv in serveurs:
            nom       = srv.get("name", "?")
            iface     = srv.get("interface", "?")
            pool_nom  = srv.get("address-pool", "?")
            bail      = srv.get("lease-time", "?")
            pool_data = pool_par_nom.get(pool_nom, {})
            plage     = pool_data.get("ranges", "?")
            desac     = "X" in srv.get("_flags", "")
            couleur   = ROUGE if desac else ""
            print(f"  {col(nom,20,couleur)} {col(iface,12)} {col(pool_nom,18)} {col(plage,34)} {bail}")

    # Baux actifs
    if leases:
        print(f"\n  {GRAS}Baux actifs{RESET}")
        print("  " + "─" * 70)
        en_tete2 = f"  {'IP':<18} {'MAC':<20} {'Hostname':<18} {'Statut'}"
        print(en_tete2)
        print("  " + "─" * 70)
        for lease in leases:
            ip_l     = lease.get("address", "?")
            mac      = lease.get("mac-address", "?")
            host     = lease.get("host-name", lease.get("comment", "—"))
            statut   = lease.get("status", "?")
            couleur  = VERT if statut == "bound" else JAUNE
            print(f"  {col(ip_l,18)} {col(mac,20)} {col(host,18)} {couleur}{statut}{RESET}")
    else:
        print(f"\n  {DIM}Aucun bail DHCP actif.{RESET}")


def afficher_dns(dns_global, statiques):
    """Affiche la configuration DNS."""
    section("DNS")

    upstream = dns_global.get("servers", dns_global.get("server", "—"))
    distant  = dns_global.get("allow-remote-requests", "—")
    print(f"  Serveurs upstream    : {BLEU}{upstream}{RESET}")
    print(f"  Requetes distantes   : {'oui' if distant == 'yes' else 'non'}")

    if statiques:
        print(f"\n  {GRAS}Entrees statiques{RESET}")
        print("  " + "─" * 40)
        print(f"  {'Nom':<30} {'Adresse'}")
        print("  " + "─" * 40)
        for e in statiques:
            nom = e.get("name", "?")
            adr = e.get("address", "?")
            print(f"  {col(nom,30)} {adr}")
    else:
        print(f"\n  {DIM}Aucune entree DNS statique.{RESET}")


def afficher_routes(routes):
    """Affiche les routes statiques et connectées."""
    section("ROUTES")

    if not routes:
        print(f"  {DIM}Aucune route trouvee.{RESET}")
        return

    print(f"  {'Destination':<22} {'Passerelle':<22} {'Distance':<10} {'Flags'}")
    print("  " + "─" * 62)

    for r in routes:
        dest     = r.get("dst-address", "?")
        gw       = r.get("gateway", "?")
        dist     = r.get("distance", "?")
        flags    = r.get("_flags", "")
        desac    = "X" in flags
        dynamic  = "D" in flags
        couleur  = ROUGE if desac else (DIM if dynamic else "")
        print(f"  {col(dest,22,couleur)} {col(gw,22)} {col(dist,10)} {DIM}{flags}{RESET}")


def afficher_systeme(sys_data):
    """Affiche les informations système."""
    section("INFORMATIONS SYSTEME")

    champs = [
        ("identity",          "Identite"),
        ("board-name",        "Modele"),
        ("version",           "RouterOS"),
        ("uptime",            "Uptime"),
        ("cpu-load",          "CPU"),
        ("free-memory",       "RAM libre"),
        ("total-memory",      "RAM totale"),
        ("architecture-name", "Architecture"),
    ]

    for cle, label in champs:
        valeur = sys_data.get(cle, "")
        if valeur:
            # Formatage spécial pour la RAM (en bytes → MB)
            if "memory" in cle:
                try:
                    valeur = f"{int(valeur) // (1024*1024)} MB"
                except ValueError:
                    pass
            if cle == "cpu-load":
                valeur = f"{valeur}%"
            print(f"  {label:<20} : {BLEU}{valeur}{RESET}")


# ─────────────────────────────────────────────
# Export texte
# ─────────────────────────────────────────────

def exporter_texte(ip, toutes_donnees, chemin):
    """Sauvegarde toutes les sorties SSH brutes dans un fichier texte."""
    os.makedirs(os.path.dirname(chemin), exist_ok=True)
    maintenant = datetime.datetime.now().strftime("%Y-%m-%d %H:%M:%S")

    with open(chemin, "w", encoding="utf-8") as f:
        f.write(f"Auto-Deploy — Export configuration MikroTik\n")
        f.write(f"IP : {ip}\n")
        f.write(f"Date : {maintenant}\n")
        f.write("=" * 60 + "\n\n")

        for label, sortie in toutes_donnees.items():
            f.write(f"\n{'─' * 60}\n")
            f.write(f"  {label}\n")
            f.write(f"{'─' * 60}\n")
            f.write(sortie.strip() + "\n")


# ─────────────────────────────────────────────
# Rapport HTML snapshot
# ─────────────────────────────────────────────

def generer_rapport_html(ip, sys_data, adresses, interfaces_raw,
                          serveurs_dhcp, pools_dhcp, leases_dhcp,
                          dns_global, dns_statiques, routes):
    """Génère un rapport HTML statique de la configuration actuelle."""

    maintenant = datetime.datetime.now().strftime("%Y-%m-%d %H:%M:%S")
    identite   = sys_data.get("identity", ip)
    modele     = sys_data.get("board-name", "MikroTik")
    version    = sys_data.get("version", "—")
    uptime     = sys_data.get("uptime", "—")

    def esc(t):
        return str(t).replace("&","&amp;").replace("<","&lt;").replace(">","&gt;")

    # ── Interfaces ────────────────────────────────────────────────────────
    ip_par_iface = {}
    for a in adresses:
        iface = a.get("interface", "")
        ip_par_iface.setdefault(iface, []).append(a.get("address", ""))

    lignes_ifaces = ""
    for iface in interfaces_raw:
        nom   = esc(iface.get("name", iface.get("default-name", "?")))
        flags = iface.get("_flags", "")
        desac = "X" in flags
        badge = '<span class="badge-inactif">inactif</span>' if desac else '<span class="badge-actif">actif</span>'
        ips   = ip_par_iface.get(iface.get("name",""), ["—"])
        for i, ip_a in enumerate(ips):
            if i == 0:
                lignes_ifaces += f"<tr><td>{nom}</td><td><code>{esc(ip_a)}</code></td><td>{badge}</td><td><code>{esc(flags)}</code></td></tr>\n"
            else:
                lignes_ifaces += f"<tr><td></td><td><code>{esc(ip_a)}</code></td><td></td><td></td></tr>\n"

    # ── DHCP ──────────────────────────────────────────────────────────────
    pool_par_nom = {p.get("name",""): p for p in pools_dhcp}
    lignes_dhcp  = ""
    for srv in serveurs_dhcp:
        nom      = esc(srv.get("name","?"))
        iface    = esc(srv.get("interface","?"))
        pool_nom = srv.get("address-pool","?")
        bail     = esc(srv.get("lease-time","?"))
        plage    = esc(pool_par_nom.get(pool_nom,{}).get("ranges","?"))
        lignes_dhcp += f"<tr><td>{nom}</td><td>{iface}</td><td><code>{plage}</code></td><td>{bail}</td></tr>\n"

    lignes_leases = ""
    for lease in leases_dhcp:
        ip_l    = esc(lease.get("address","?"))
        mac     = esc(lease.get("mac-address","?"))
        host    = esc(lease.get("host-name", lease.get("comment","—")))
        statut  = lease.get("status","?")
        badge   = f'<span class="badge-actif">{esc(statut)}</span>' if statut == "bound" else f'<span class="badge-warn">{esc(statut)}</span>'
        lignes_leases += f"<tr><td><code>{ip_l}</code></td><td><code>{mac}</code></td><td>{host}</td><td>{badge}</td></tr>\n"

    # ── DNS ───────────────────────────────────────────────────────────────
    upstream      = esc(dns_global.get("servers", dns_global.get("server","—")))
    distant       = "oui" if dns_global.get("allow-remote-requests","") == "yes" else "non"
    lignes_dns    = ""
    for e in dns_statiques:
        lignes_dns += f"<tr><td>{esc(e.get('name','?'))}</td><td><code>{esc(e.get('address','?'))}</code></td></tr>\n"

    # ── Routes ────────────────────────────────────────────────────────────
    lignes_routes = ""
    for r in routes:
        dest  = esc(r.get("dst-address","?"))
        gw    = esc(r.get("gateway","?"))
        dist  = esc(r.get("distance","?"))
        flags = r.get("_flags","")
        desac = "X" in flags
        cls   = ' class="row-dim"' if desac else ""
        lignes_routes += f"<tr{cls}><td><code>{dest}</code></td><td><code>{gw}</code></td><td>{dist}</td><td><code>{esc(flags)}</code></td></tr>\n"

    html = f"""<!DOCTYPE html>
<html lang="fr">
<head>
<meta charset="UTF-8">
<title>Auto-Deploy — Config {esc(ip)}</title>
<style>
    @import url('https://fonts.googleapis.com/css2?family=Fira+Code:wght@400;600&family=Inter:wght@400;500;600&display=swap');
    :root {{
        --bg: #f5f6f8; --surface: #fff; --border: #dde0e8;
        --text: #1a1e2a; --dim: #8a92a8; --accent: #2563eb;
        --vert: #166534; --vert-bg: #dcfce7; --vert-bord: #bbf7d0;
        --rouge: #991b1b; --rouge-bg: #fee2e2;
        --jaune: #92400e; --jaune-bg: #fef3c7;
        --radius: 8px;
    }}
    *, *::before, *::after {{ box-sizing: border-box; margin: 0; padding: 0; }}
    body {{ font-family: 'Inter', sans-serif; font-size: 14px; background: var(--bg); color: var(--text); padding: 2rem 1.5rem 4rem; }}
    .page {{ max-width: 1000px; margin: 0 auto; }}

    header {{ margin-bottom: 2.5rem; padding-bottom: 1.25rem; border-bottom: 1px solid var(--border); display: flex; justify-content: space-between; align-items: flex-end; flex-wrap: wrap; gap: 1rem; }}
    .logo {{ font-size: 1.4rem; font-weight: 600; }} .logo span {{ color: var(--accent); }}
    .logo-sub {{ font-size: 0.9rem; color: var(--dim); margin-top: 0.2rem; }}
    .meta {{ font-family: 'Fira Code', monospace; font-size: 0.8rem; color: var(--dim); text-align: right; line-height: 1.8; }}
    .meta strong {{ color: var(--text); }}

    .info-bar {{ display: flex; gap: 1rem; flex-wrap: wrap; margin-bottom: 2rem; }}
    .info-pill {{ background: var(--surface); border: 1px solid var(--border); border-radius: 20px; padding: 0.4rem 1rem; font-size: 0.82rem; color: var(--dim); }}
    .info-pill strong {{ color: var(--text); font-weight: 500; }}

    .section {{ margin-bottom: 2rem; }}
    .section-header {{ display: flex; align-items: center; gap: 0.6rem; margin-bottom: 0.75rem; cursor: pointer; user-select: none; }}
    .section-header h2 {{ font-size: 0.78rem; font-weight: 600; text-transform: uppercase; letter-spacing: 0.07em; color: var(--dim); }}
    .section-header .trait {{ flex: 1; height: 1px; background: var(--border); }}
    .toggle {{ font-size: 0.6rem; color: var(--dim); border: 1px solid var(--border); border-radius: 3px; width: 18px; height: 18px; display: flex; align-items: center; justify-content: center; transition: transform 0.2s; }}
    .section-header.ouvert .toggle {{ transform: rotate(90deg); color: var(--accent); }}

    .section-body {{ display: none; }}
    .section-body.visible {{ display: block; }}

    .tableau-wrap {{ border: 1px solid var(--border); border-radius: var(--radius); overflow: hidden; }}
    table {{ width: 100%; border-collapse: collapse; background: var(--surface); }}
    thead th {{ background: #f0f1f4; padding: 0.6rem 1rem; text-align: left; font-size: 0.75rem; font-weight: 600; text-transform: uppercase; letter-spacing: 0.05em; color: var(--dim); border-bottom: 1px solid var(--border); }}
    tbody td {{ padding: 0.65rem 1rem; font-size: 0.88rem; border-bottom: 1px solid var(--border); vertical-align: middle; }}
    tbody tr:last-child td {{ border-bottom: none; }}
    tbody tr:hover {{ background: #f8f9ff; }}
    code {{ font-family: 'Fira Code', monospace; font-size: 0.82rem; color: #334155; background: #f1f5f9; padding: 1px 5px; border-radius: 3px; }}
    .row-dim td {{ opacity: 0.45; }}

    .badge-actif  {{ display: inline-block; padding: 0.15em 0.6em; border-radius: 4px; font-size: 0.75rem; font-weight: 500; background: var(--vert-bg); color: var(--vert); border: 1px solid var(--vert-bord); }}
    .badge-inactif {{ display: inline-block; padding: 0.15em 0.6em; border-radius: 4px; font-size: 0.75rem; font-weight: 500; background: var(--rouge-bg); color: var(--rouge); border: 1px solid #fecaca; }}
    .badge-warn {{ display: inline-block; padding: 0.15em 0.6em; border-radius: 4px; font-size: 0.75rem; font-weight: 500; background: var(--jaune-bg); color: var(--jaune); }}

    .kv-grid {{ display: grid; grid-template-columns: repeat(auto-fill, minmax(260px, 1fr)); gap: 0.6rem; }}
    .kv-item {{ background: var(--surface); border: 1px solid var(--border); border-radius: var(--radius); padding: 0.75rem 1rem; }}
    .kv-label {{ font-size: 0.72rem; font-weight: 600; text-transform: uppercase; letter-spacing: 0.06em; color: var(--dim); margin-bottom: 0.2rem; }}
    .kv-value {{ font-family: 'Fira Code', monospace; font-size: 0.9rem; color: var(--text); }}

    .dns-meta {{ background: var(--surface); border: 1px solid var(--border); border-radius: var(--radius); padding: 0.85rem 1.1rem; margin-bottom: 1rem; font-size: 0.88rem; display: flex; gap: 2rem; flex-wrap: wrap; }}
    .dns-meta span {{ color: var(--dim); }} .dns-meta strong {{ color: var(--text); }}

    footer {{ margin-top: 3rem; padding-top: 1rem; border-top: 1px solid var(--border); font-size: 0.82rem; color: var(--dim); display: flex; justify-content: space-between; }}
</style>
</head>
<body>
<div class="page">

<header>
  <div>
    <div class="logo">Auto<span>-Deploy</span></div>
    <div class="logo-sub">Snapshot de configuration — {esc(ip)}</div>
  </div>
  <div class="meta">
    <span>Equipement &nbsp;<strong>{esc(identite)}</strong></span><br>
    <span>Capture le &nbsp;<strong>{maintenant}</strong></span>
  </div>
</header>

<div class="info-bar">
  <div class="info-pill"><span>Identite</span> &nbsp;<strong>{esc(identite)}</strong></div>
  <div class="info-pill"><span>Modele</span> &nbsp;<strong>{esc(modele)}</strong></div>
  <div class="info-pill"><span>RouterOS</span> &nbsp;<strong>{esc(version)}</strong></div>
  <div class="info-pill"><span>Uptime</span> &nbsp;<strong>{esc(uptime)}</strong></div>
</div>

<!-- INTERFACES -->
<div class="section">
  <div class="section-header ouvert" onclick="basculer(this)">
    <h2>Interfaces &amp; Adresses IP</h2>
    <div class="trait"></div>
    <div class="toggle">▶</div>
  </div>
  <div class="section-body visible">
    <div class="tableau-wrap">
      <table>
        <thead><tr><th>Interface</th><th>Adresse IP</th><th>Statut</th><th>Flags</th></tr></thead>
        <tbody>{lignes_ifaces or '<tr><td colspan="4"><em>Aucune interface</em></td></tr>'}</tbody>
      </table>
    </div>
  </div>
</div>

<!-- DHCP -->
<div class="section">
  <div class="section-header ouvert" onclick="basculer(this)">
    <h2>Serveurs DHCP</h2>
    <div class="trait"></div>
    <div class="toggle">▶</div>
  </div>
  <div class="section-body visible">
    <div class="tableau-wrap" style="margin-bottom:1rem">
      <table>
        <thead><tr><th>Nom</th><th>Interface</th><th>Plage</th><th>Bail</th></tr></thead>
        <tbody>{lignes_dhcp or '<tr><td colspan="4"><em>Aucun serveur DHCP</em></td></tr>'}</tbody>
      </table>
    </div>
    {"<p style='font-size:0.78rem;font-weight:600;text-transform:uppercase;letter-spacing:0.06em;color:var(--dim);margin-bottom:0.5rem'>Baux actifs</p><div class='tableau-wrap'><table><thead><tr><th>IP</th><th>MAC</th><th>Hostname</th><th>Statut</th></tr></thead><tbody>" + lignes_leases + "</tbody></table></div>" if lignes_leases else "<p style='color:var(--dim);font-size:0.85rem'>Aucun bail DHCP actif.</p>"}
  </div>
</div>

<!-- DNS -->
<div class="section">
  <div class="section-header ouvert" onclick="basculer(this)">
    <h2>DNS</h2>
    <div class="trait"></div>
    <div class="toggle">▶</div>
  </div>
  <div class="section-body visible">
    <div class="dns-meta">
      <div><span>Serveurs upstream</span> &nbsp;<strong>{upstream}</strong></div>
      <div><span>Requetes distantes</span> &nbsp;<strong>{distant}</strong></div>
    </div>
    <div class="tableau-wrap">
      <table>
        <thead><tr><th>Nom de domaine</th><th>Adresse</th></tr></thead>
        <tbody>{lignes_dns or '<tr><td colspan="2"><em>Aucune entree statique</em></td></tr>'}</tbody>
      </table>
    </div>
  </div>
</div>

<!-- ROUTES -->
<div class="section">
  <div class="section-header ouvert" onclick="basculer(this)">
    <h2>Routes</h2>
    <div class="trait"></div>
    <div class="toggle">▶</div>
  </div>
  <div class="section-body visible">
    <div class="tableau-wrap">
      <table>
        <thead><tr><th>Destination</th><th>Passerelle</th><th>Distance</th><th>Flags</th></tr></thead>
        <tbody>{lignes_routes or '<tr><td colspan="4"><em>Aucune route</em></td></tr>'}</tbody>
      </table>
    </div>
  </div>
</div>

<!-- SYSTEME -->
<div class="section">
  <div class="section-header ouvert" onclick="basculer(this)">
    <h2>Informations systeme</h2>
    <div class="trait"></div>
    <div class="toggle">▶</div>
  </div>
  <div class="section-body visible">
    <div class="kv-grid">
      {"".join(f'<div class="kv-item"><div class="kv-label">{esc(k)}</div><div class="kv-value">{esc(v)}</div></div>' for k,v in sys_data.items() if not k.startswith("_") and v)}
    </div>
  </div>
</div>

<footer>
  <span>Auto-Deploy v1.0 &mdash; IUT de Beziers</span>
  <span>Snapshot du {maintenant}</span>
</footer>

</div>
<script>
function basculer(header) {{
    header.classList.toggle("ouvert");
    var body = header.nextElementSibling;
    body.classList.toggle("visible");
}}
</script>
</body>
</html>"""

    return html


# ─────────────────────────────────────────────
# Récupération complète de la config
# ─────────────────────────────────────────────

def recuperer_config(ip, utilisateur):
    """
    Exécute toutes les commandes SSH et retourne un dict
    avec les données parsées et les sorties brutes.
    """
    commandes = {
        "Adresses IP":         "/ip address print terse",
        "Interfaces":          "/interface print terse",
        "Pools DHCP":          "/ip pool print terse",
        "Serveurs DHCP":       "/ip dhcp-server print terse",
        "Réseaux DHCP":        "/ip dhcp-server network print terse",
        "Baux DHCP":           "/ip dhcp-server lease print terse",
        "DNS global":          "/ip dns print",
        "DNS statiques":       "/ip dns static print terse",
        "Routes":              "/ip route print terse",
        "Identite systeme":    "/system identity print",
        "Ressources systeme":  "/system resource print",
    }

    print(f"  Recuperation de la configuration...")
    brutes = {}
    for label, cmd in commandes.items():
        print(f"  {DIM}{label}...{RESET}", end=" ", flush=True)
        sortie = recuperer_section(ip, utilisateur, cmd, timeout=config.TIMEOUT_SSH)
        brutes[label] = sortie or ""
        print(f"{VERT}OK{RESET}" if sortie else f"{JAUNE}vide{RESET}")

    # Parsing
    adresses       = parser_terse(brutes["Adresses IP"])
    interfaces_raw = parser_terse(brutes["Interfaces"])
    pools          = parser_terse(brutes["Pools DHCP"])
    serveurs_dhcp  = parser_terse(brutes["Serveurs DHCP"])
    leases         = parser_terse(brutes["Baux DHCP"])
    dns_statiques  = parser_terse(brutes["DNS statiques"])
    routes         = parser_terse(brutes["Routes"])

    # DNS global et système : format clé: valeur
    dns_global = parser_kv_simple(brutes["DNS global"])
    sys_res    = parser_kv_simple(brutes["Ressources systeme"])
    sys_id     = parser_kv_simple(brutes["Identite systeme"])
    sys_data   = {**sys_id, **sys_res}

    return {
        "adresses":       adresses,
        "interfaces":     interfaces_raw,
        "pools":          pools,
        "serveurs_dhcp":  serveurs_dhcp,
        "leases":         leases,
        "dns_global":     dns_global,
        "dns_statiques":  dns_statiques,
        "routes":         routes,
        "systeme":        sys_data,
        "brutes":         brutes,
    }


# ─────────────────────────────────────────────
# Point d'entrée
# ─────────────────────────────────────────────

def main():
    print(f"\n{GRAS}{'═' * 46}{RESET}")
    print(f"{GRAS}  AFFICHAGE DE LA CONFIGURATION ACTUELLE{RESET}")
    print(f"{GRAS}{'═' * 46}{RESET}")

    # Saisie connexion
    print()
    ip          = input("  IP du MikroTik : ").strip()
    utilisateur = input("  Utilisateur SSH (defaut : admin) : ").strip() or "admin"

    if not ip:
        print(f"  {ROUGE}IP manquante.{RESET}")
        sys.exit(1)

    # Ping
    print(f"\n  Ping de {ip}...", end=" ", flush=True)
    if ping(ip):
        print(f"{VERT}Joignable{RESET}")
    else:
        print(f"{ROUGE}Injoignable{RESET}")
        rep = input("  Continuer quand meme ? (oui/non) : ").strip().lower()
        if rep not in ("oui", "o", "yes", "y"):
            return

    # Récupération SSH
    print(f"\n  Connexion SSH a {utilisateur}@{ip}...")
    donnees = recuperer_config(ip, utilisateur)

    # Affichage
    afficher_interfaces(donnees["adresses"], donnees["interfaces"])
    afficher_dhcp(donnees["serveurs_dhcp"], donnees["pools"],
                  donnees["leases"], [])
    afficher_dns(donnees["dns_global"], donnees["dns_statiques"])
    afficher_routes(donnees["routes"])
    afficher_systeme(donnees["systeme"])

    print(f"\n{GRAS}{'═' * 46}{RESET}\n")

    # Export texte
    if input("  Exporter cette configuration ? (oui/non) : ").strip().lower() in ("oui", "o", "yes", "y"):
        dossier_exports = os.path.join(config.DOSSIER_RACINE, "exports")
        os.makedirs(dossier_exports, exist_ok=True)
        horodatage  = datetime.datetime.now().strftime("%Y%m%d_%H%M%S")
        nom_fichier = f"config_{ip.replace('.', '-')}_{horodatage}.txt"
        chemin_txt  = os.path.join(dossier_exports, nom_fichier)
        exporter_texte(ip, donnees["brutes"], chemin_txt)
        print(f"  {VERT}Sauvegarde :{RESET} exports/{nom_fichier}")

    # Rapport HTML
    if input("  Generer un rapport HTML ? (oui/non) : ").strip().lower() in ("oui", "o", "yes", "y"):
        os.makedirs(config.DOSSIER_RAPPORTS, exist_ok=True)
        horodatage  = datetime.datetime.now().strftime("%Y%m%d_%H%M%S")
        nom_rapport = f"config_{ip.replace('.', '-')}_{horodatage}.html"
        chemin_html = os.path.join(config.DOSSIER_RAPPORTS, nom_rapport)

        html = generer_rapport_html(
            ip,
            donnees["systeme"],
            donnees["adresses"],
            donnees["interfaces"],
            donnees["serveurs_dhcp"],
            donnees["pools"],
            donnees["leases"],
            donnees["dns_global"],
            donnees["dns_statiques"],
            donnees["routes"],
        )
        with open(chemin_html, "w", encoding="utf-8") as f:
            f.write(html)
        print(f"  {VERT}Rapport genere :{RESET} rapports/{nom_rapport}")
        webbrowser.open(f"file:///{chemin_html.replace(os.sep, '/')}")


if __name__ == "__main__":
    main()
