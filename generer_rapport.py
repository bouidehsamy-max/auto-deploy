"""
generer_rapport.py — Génère un rapport HTML statique à partir des logs XML

Usage :
    python generer_rapport.py
"""

import os
import sys
import xml.etree.ElementTree as ET

import config
import utils


# ─────────────────────────────────────────────
# Lecture des logs XML
# ─────────────────────────────────────────────

def charger_tous_les_logs(dossier_logs):
    """
    Parcourt le dossier logs/ et retourne une liste de dictionnaires,
    un par fichier XML de log, triée du plus récent au plus ancien.
    """
    logs = []

    if not os.path.isdir(dossier_logs):
        return logs

    for nom_fichier in os.listdir(dossier_logs):
        if not nom_fichier.endswith(".xml"):
            continue
        chemin = os.path.join(dossier_logs, nom_fichier)
        log = _parser_log_xml(chemin)
        if log:
            log["fichier"] = nom_fichier
            logs.append(log)

    # Tri par horodatage réel (champ XML), plus récent en premier
    logs.sort(key=lambda l: l["horodatage"], reverse=True)

    return logs


def _parser_log_xml(chemin):
    """Parse un fichier XML de log et retourne un dictionnaire."""
    try:
        arbre = ET.parse(chemin)
        racine = arbre.getroot()

        commandes = [
            cmd.text or ""
            for cmd in racine.findall("commandes_executees/commande")
        ]

        # Détermination du type de log depuis le nom de fichier
        nom = os.path.basename(chemin)
        if nom.startswith("verif_"):
            type_log = "verif"
        elif nom.startswith("reseau_"):
            type_log = "reseau"
        else:
            type_log = "deploy"

        return {
            "horodatage":   racine.findtext("horodatage", default=""),
            "equipement":   racine.findtext("equipement", default=""),
            "ip":           racine.findtext("ip", default=""),
            "type":         racine.findtext("type", default=""),
            "statut":       racine.findtext("statut", default=""),
            "nb_commandes": racine.findtext("nb_commandes", default="0"),
            "simulation":   racine.findtext("simulation", default="non"),
            "commandes":    commandes,
            "sortie":       racine.findtext("sortie", default=""),
            "erreurs":      racine.findtext("erreurs", default=""),
            "type_log":     type_log,
        }
    except ET.ParseError as e:
        print(f"  [AVERTISSEMENT] Log XML ignoré (malformé) : {os.path.basename(chemin)} — {e}")
        return None


# ─────────────────────────────────────────────
# Calcul des statistiques
# ─────────────────────────────────────────────

def calculer_stats(logs):
    """Retourne un dictionnaire de statistiques globales sur les déploiements."""
    total   = len(logs)
    succes  = sum(1 for l in logs if l["statut"] == "succes")
    echecs  = total - succes
    taux    = round((succes / total) * 100) if total > 0 else 0

    equipements = sorted(set(l["equipement"] for l in logs))

    return {
        "total":       total,
        "succes":      succes,
        "echecs":      echecs,
        "taux":        taux,
        "equipements": equipements,
    }


# ─────────────────────────────────────────────
# Génération HTML
# ─────────────────────────────────────────────

def echapper_html(texte):
    """Échappe les caractères spéciaux HTML pour éviter les injections dans le rapport."""
    return (
        texte
        .replace("&", "&amp;")
        .replace("<", "&lt;")
        .replace(">", "&gt;")
        .replace('"', "&quot;")
        .replace("'", "&#39;")
    )


def generer_lignes_tableau(logs):
    """Génère le HTML des lignes du tableau pour chaque log."""
    lignes = []
    for i, log in enumerate(logs):
        statut          = log["statut"]
        est_succes      = statut == "succes"
        classe_statut   = "statut-succes" if est_succes else "statut-echec"
        label_statut    = "Succès" if est_succes else "Échec"
        sim_html        = '<span class="badge-sim">sim.</span>' if log["simulation"] == "oui" else ""
        equipement_safe = echapper_html(log["equipement"])

        # Tag deploy / verif / reseau
        type_log = log.get("type_log", "deploy")
        if type_log == "verif":
            classe_type = "tag-verif"
            label_type  = "Vérification"
        elif type_log == "reseau":
            classe_type = "tag-reseau"
            label_type  = "Plan réseau"
        else:
            classe_type = "tag-deploy"
            label_type  = "Déploiement"

        # Ligne principale cliquable
        lignes.append(f"""
        <tr class="ligne-principale" id="ligne-{i}"
            data-statut="{statut}" data-equipement="{equipement_safe}" data-index="{i}"
            onclick="basculerDetails({i})" title="Cliquer pour afficher les détails">
            <td class="col-date">{echapper_html(log['horodatage'])}</td>
            <td class="col-nom">{equipement_safe}</td>
            <td class="col-ip">{echapper_html(log['ip'])}</td>
            <td><span class="tag-type {classe_type}">{label_type}</span></td>
            <td><span class="badge {classe_statut}">● {label_statut} {sim_html}</span></td>
            <td class="col-cmds">{echapper_html(log['nb_commandes'])}</td>
            <td class="col-toggle"><span class="toggle-icone" id="toggle-{i}">▶</span></td>
        </tr>""")

        # Construction des commandes
        cmds_html = "\n".join(
            f"<li>{echapper_html(c)}</li>"
            for c in log["commandes"]
        ) or "<li><em>Aucune commande enregistrée</em></li>"

        sortie_html  = echapper_html(log["sortie"])  if log["sortie"]  else "<em>Aucune sortie</em>"

        # Filtrer le message SSH bénin sur MikroTik (pas une vraie erreur)
        erreurs_brutes = log["erreurs"]
        erreurs_reelles = "\n".join(
            l for l in erreurs_brutes.splitlines()
            if "Pseudo-terminal will not be allocated" not in l
        ).strip()
        erreurs_html = echapper_html(erreurs_reelles) if erreurs_reelles else "<em>Aucune erreur</em>"
        classe_err   = "terminal-pre erreur" if erreurs_reelles else "terminal-pre"

        # Ligne de détails avec animation via max-height
        lignes.append(f"""
        <tr class="ligne-details">
            <td colspan="7">
                <div class="details-wrapper" id="wrapper-{i}">
                    <div class="details-contenu">

                        <!-- Colonne 1 : commandes -->
                        <div>
                            <p class="details-section-titre">Commandes</p>
                            <ul class="liste-commandes">{cmds_html}</ul>
                        </div>

                        <!-- Colonne 2 : sortie SSH -->
                        <div>
                            <p class="details-section-titre">Sortie SSH</p>
                            <div class="terminal-bloc">
                                <div class="terminal-header">
                                    <span class="terminal-dot dot-rouge"></span>
                                    <span class="terminal-dot dot-orange"></span>
                                    <span class="terminal-dot dot-vert"></span>
                                    <span class="terminal-label">ssh — stdout</span>
                                </div>
                                <pre class="terminal-pre">{sortie_html}</pre>
                            </div>
                        </div>

                        <!-- Colonne 3 : erreurs -->
                        <div>
                            <p class="details-section-titre">Erreurs</p>
                            <div class="terminal-bloc">
                                <div class="terminal-header">
                                    <span class="terminal-dot dot-rouge"></span>
                                    <span class="terminal-dot dot-orange"></span>
                                    <span class="terminal-dot dot-vert"></span>
                                    <span class="terminal-label">ssh — stderr</span>
                                </div>
                                <pre class="{classe_err}">{erreurs_html}</pre>
                            </div>
                        </div>

                    </div>
                </div>
            </td>
        </tr>""")

    return "\n".join(lignes)


def generer_options_equipements(equipements):
    """Génère les balises <option> pour le filtre d'équipement."""
    options = ['<option value="">Tous les équipements</option>']
    for eq in equipements:
        eq_safe = echapper_html(eq)
        options.append(f'<option value="{eq_safe}">{eq_safe}</option>')
    return "\n".join(options)


def generer_html(logs, stats, date_generation):
    """Assemble le fichier HTML complet (CSS + JS intégrés)."""

    lignes_tableau      = generer_lignes_tableau(logs)
    options_equipements = generer_options_equipements(stats["equipements"])

    message_vide = "" if logs else '<p class="message-vide">◆ Aucun déploiement enregistré dans les logs.</p>'

    return f"""<!DOCTYPE html>
<html lang="fr">
<head>
    <meta charset="UTF-8">
    <meta name="viewport" content="width=device-width, initial-scale=1.0">
    <title>Auto-Deploy — Rapport réseau</title>

    <!-- Polices Google Fonts : Inter (interface) + Fira Code (données mono) -->
    <style>
        @import url('https://fonts.googleapis.com/css2?family=Fira+Code:wght@400;600&family=Inter:wght@400;500;600&display=swap');

        :root {{
            --bg-page:       #f5f6f8;
            --bg-surface:    #ffffff;
            --bg-raised:     #f0f1f4;
            --bg-detail:     #f8f9fb;
            --bg-terminal:   #1e2228;

            --border:        #dde0e8;
            --border-light:  #c8cdd8;

            --text-primary:  #1a1e2a;
            --text-secondary:#4a5268;
            --text-dim:      #8a92a8;

            --accent:        #2563eb;
            --accent-dim:    #dbeafe;

            --succes:        #166534;
            --succes-bg:     #dcfce7;
            --succes-border: #bbf7d0;

            --echec:         #991b1b;
            --echec-bg:      #fee2e2;
            --echec-border:  #fecaca;

            --sim:           #1d4ed8;

            --radius:        6px;
            --radius-lg:     10px;
        }}

        /* ── Reset ── */
        *, *::before, *::after {{ box-sizing: border-box; margin: 0; padding: 0; }}

        /* ── Base ── */
        body {{
            font-family: 'Inter', system-ui, sans-serif;
            font-size: 15px;
            font-weight: 400;
            background: var(--bg-page);
            color: var(--text-primary);
            min-height: 100vh;
            padding: 2.5rem 1.5rem 4rem;
        }}

        /* ── Conteneur centré ── */
        .page {{
            max-width: 960px;
            margin: 0 auto;
        }}

        /* ════════════════════════════════════
           HEADER
        ════════════════════════════════════ */
        header {{
            margin-bottom: 3rem;
            padding-bottom: 1.5rem;
            border-bottom: 1px solid var(--border);
            display: flex;
            align-items: flex-end;
            justify-content: space-between;
            flex-wrap: wrap;
            gap: 1rem;
        }}

        .header-gauche {{}}

        /* Logo texte */
        .logo {{
            display: flex;
            align-items: center;
            gap: 0.75rem;
            margin-bottom: 0.35rem;
        }}
.logo-texte {{
            font-family: 'Inter', sans-serif;
            font-size: 1.5rem;
            font-weight: 600;
            letter-spacing: -0.02em;
            color: var(--text-primary);
        }}
        .logo-texte span {{
            color: var(--accent);
        }}
        .logo-version {{
            font-family: 'Fira Code', monospace;
            font-size: 0.75rem;
            color: var(--text-dim);
            border: 1px solid var(--border-light);
            border-radius: 3px;
            padding: 1px 6px;
            vertical-align: middle;
            margin-left: 6px;
        }}

        .header-sous-titre {{
            font-size: 0.95rem;
            color: var(--text-secondary);
            padding-left: 3.2rem;
        }}

        .header-droite {{
            text-align: right;
        }}
        .header-meta {{
            font-family: 'Fira Code', monospace;
            font-size: 0.82rem;
            color: var(--text-secondary);
            line-height: 1.9;
        }}
        .header-meta strong {{
            color: var(--text-primary);
            font-weight: 500;
        }}

        /* ════════════════════════════════════
           CARTES DE STATISTIQUES
        ════════════════════════════════════ */
        .stats-grille {{
            display: grid;
            grid-template-columns: repeat(4, 1fr);
            gap: 1rem;
            margin-bottom: 2.5rem;
        }}

        .stat-carte {{
            background: var(--bg-surface);
            border: 1px solid var(--border);
            border-left: 3px solid var(--border-light);
            border-radius: var(--radius-lg);
            padding: 1.25rem 1.25rem 1.1rem;
            position: relative;
            overflow: hidden;
            transition: border-left-color 0.2s;
        }}
        /* Trait de couleur sur la gauche selon le type de carte */
        .stat-carte.carte-total   {{ border-left-color: var(--accent);  }}
        .stat-carte.carte-succes  {{ border-left-color: var(--succes);  }}
        .stat-carte.carte-echec   {{ border-left-color: var(--echec);   }}
        .stat-carte.carte-taux    {{ border-left-color: #a78bfa;        }} /* violet doux */

        /* Reflet décoratif en haut à droite */
        .stat-carte::after {{
            content: '';
            position: absolute;
            top: 0; right: 0;
            width: 60px; height: 60px;
            border-radius: 50%;
            opacity: 0.04;
            background: white;
            transform: translate(20px, -20px);
        }}

        .stat-icone {{
            font-size: 0.8rem;
            color: var(--text-dim);
            margin-bottom: 0.5rem;
            display: block;
        }}
        .chiffre {{
            font-family: 'Fira Code', monospace;
            font-size: 2rem;
            font-weight: 600;
            line-height: 1;
            display: block;
            margin-bottom: 0.4rem;
            color: var(--text-primary);
        }}
        .chiffre.succes {{ color: var(--succes); }}
        .chiffre.echec  {{ color: var(--echec);  }}
        .chiffre.taux   {{ color: #4f46e5;       }}
        .chiffre.total  {{ color: var(--accent);  }}

        .libelle {{
            font-size: 0.78rem;
            font-weight: 500;
            color: var(--text-dim);
            text-transform: uppercase;
            letter-spacing: 0.06em;
        }}

        /* ════════════════════════════════════
           BARRE DE FILTRES
        ════════════════════════════════════ */
        .filtres-conteneur {{
            margin-bottom: 1.25rem;
        }}
        .filtres-titre {{
            font-size: 0.78rem;
            font-weight: 500;
            text-transform: uppercase;
            letter-spacing: 0.07em;
            color: var(--text-dim);
            margin-bottom: 0.6rem;
        }}
        .filtres {{
            display: flex;
            flex-wrap: wrap;
            gap: 0.65rem;
            align-items: center;
        }}

        .groupe-filtre {{
            display: flex;
            align-items: center;
            gap: 0.5rem;
            background: var(--bg-surface);
            border: 1px solid var(--border);
            border-radius: var(--radius);
            padding: 0 0.75rem;
            height: 36px;
        }}
        .groupe-filtre label {{
            font-size: 0.8rem;
            font-weight: 500;
            color: var(--text-dim);
            text-transform: uppercase;
            letter-spacing: 0.04em;
            white-space: nowrap;
            user-select: none;
        }}
        /* séparateur vertical entre label et champ */
        .groupe-filtre .sep {{
            width: 1px;
            height: 14px;
            background: var(--border-light);
        }}
        .groupe-filtre select,
        .groupe-filtre input {{
            background: transparent;
            border: none;
            color: var(--text-primary);
            font-family: 'Inter', sans-serif;
            font-size: 0.9rem;
            outline: none;
            padding: 0;
            min-width: 0;
        }}
        .groupe-filtre select {{ cursor: pointer; }}
        .groupe-filtre input {{ width: 140px; }}
        .groupe-filtre input::placeholder {{ color: var(--text-dim); }}

        .groupe-filtre:focus-within {{
            border-color: var(--accent);
            box-shadow: 0 0 0 2px rgba(45, 212, 191, 0.12);
        }}

        /* ════════════════════════════════════
           SECTION TABLEAU
        ════════════════════════════════════ */
        .section-titre {{
            display: flex;
            align-items: center;
            gap: 0.5rem;
            margin-bottom: 0.75rem;
        }}
        .section-titre h2 {{
            font-size: 0.8rem;
            font-weight: 500;
            text-transform: uppercase;
            letter-spacing: 0.07em;
            color: var(--text-dim);
        }}
        .section-titre .trait {{
            flex: 1;
            height: 1px;
            background: var(--border);
        }}
        .section-titre .compteur {{
            font-family: 'Fira Code', monospace;
            font-size: 0.78rem;
            color: var(--text-dim);
            background: var(--bg-surface);
            border: 1px solid var(--border);
            border-radius: 3px;
            padding: 1px 7px;
        }}

        .conteneur-tableau {{
            overflow-x: auto;
            border-radius: var(--radius-lg);
            border: 1px solid var(--border);
        }}

        table {{
            width: 100%;
            border-collapse: collapse;
            background: var(--bg-surface);
        }}

        thead th {{
            background: var(--bg-raised);
            padding: 0.75rem 1rem;
            text-align: left;
            font-family: 'Inter', sans-serif;
            font-size: 0.78rem;
            font-weight: 600;
            text-transform: uppercase;
            letter-spacing: 0.05em;
            color: var(--text-secondary);
            border-bottom: 1px solid var(--border);
            white-space: nowrap;
        }}
        thead th:first-child {{ padding-left: 1.25rem; }}

        tbody tr.ligne-principale {{
            cursor: pointer;
            transition: background 0.1s;
        }}
        tbody tr.ligne-principale:nth-child(4n+1) {{
            background: #fafbfc;
        }}
        tbody tr.ligne-principale:hover {{
            background: #eef2ff;
        }}
        tbody tr.ligne-principale.ouverte {{
            background: #eff6ff;
        }}

        tbody td {{
            padding: 0.85rem 1rem;
            font-size: 0.95rem;
            border-bottom: 1px solid var(--border);
            vertical-align: middle;
        }}
        tbody td:first-child {{ padding-left: 1.25rem; }}

        td.col-date {{
            font-family: 'Fira Code', monospace;
            font-size: 0.85rem;
            color: var(--text-secondary);
            white-space: nowrap;
        }}
        td.col-ip {{
            font-family: 'Fira Code', monospace;
            font-size: 0.88rem;
            color: var(--text-secondary);
        }}
        /* Colonne équipement : gras */
        td.col-nom {{
            font-weight: 500;
        }}
        td.col-cmds {{
            font-family: 'Fira Code', monospace;
            font-size: 0.88rem;
            text-align: center;
            color: var(--text-secondary);
        }}
        td.col-toggle {{
            text-align: center;
            width: 48px;
        }}

        /* Dernière ligne : pas de bordure en bas */
        tbody tr:last-child td {{ border-bottom: none; }}

        /* ── Tag deploy / verif ── */
        .tag-type {{
            display: inline-block;
            padding: 0.2em 0.6em;
            border-radius: 4px;
            font-size: 0.75rem;
            font-weight: 500;
            border: 1px solid transparent;
        }}
        .tag-deploy {{
            background: #eff6ff;
            color: #1d4ed8;
            border-color: #bfdbfe;
        }}
        .tag-verif {{
            background: #faf5ff;
            color: #7c3aed;
            border-color: #e9d5ff;
        }}
        .tag-reseau {{
            background: #f0fdf4;
            color: #15803d;
            border-color: #bbf7d0;
        }}

        /* ── Badges statut ── */
        .badge {{
            display: inline-flex;
            align-items: center;
            gap: 0.3em;
            padding: 0.25em 0.7em;
            border-radius: 4px;
            font-size: 0.8rem;
            font-weight: 500;
            letter-spacing: 0.02em;
            border: 1px solid transparent;
        }}
        .statut-succes {{
            background: var(--succes-bg);
            color: var(--succes);
            border-color: var(--succes-border);
        }}
        .statut-echec {{
            background: var(--echec-bg);
            color: var(--echec);
            border-color: var(--echec-border);
        }}
        .badge-sim {{
            font-size: 0.65rem;
            color: var(--sim);
            opacity: 0.8;
        }}

        /* Icône de dépliage */
        .toggle-icone {{
            display: inline-block;
            font-size: 0.65rem;
            color: var(--text-dim);
            transition: transform 0.2s ease, color 0.15s;
            border: 1px solid var(--border);
            border-radius: 3px;
            width: 20px; height: 20px;
            line-height: 20px;
            text-align: center;
        }}
        tr.ligne-principale.ouverte .toggle-icone {{
            transform: rotate(90deg);
            color: var(--accent);
            border-color: var(--accent-dim);
            background: var(--accent-dim);
        }}

        /* ════════════════════════════════════
           PANNEAU DÉTAILS
        ════════════════════════════════════ */
        .ligne-details td {{
            padding: 0;
            border-bottom: 1px solid var(--border);
        }}

        /* On anime la hauteur via max-height */
        .details-wrapper {{
            overflow: hidden;
            max-height: 0;
            transition: max-height 0.3s ease;
        }}
        .details-wrapper.ouvert {{
            max-height: 800px;
        }}

        .details-contenu {{
            background: var(--bg-detail);
            padding: 1.5rem 1.5rem 1.5rem 1.75rem;
            display: grid;
            grid-template-columns: 220px 1fr 1fr;
            gap: 1.5rem;
            border-top: 1px solid var(--border);
        }}

        .details-section-titre {{
            font-size: 0.75rem;
            font-weight: 600;
            text-transform: uppercase;
            letter-spacing: 0.07em;
            color: var(--text-dim);
            margin-bottom: 0.7rem;
            display: flex;
            align-items: center;
            gap: 0.4rem;
        }}
        .details-section-titre::after {{
            content: '';
            flex: 1;
            height: 1px;
            background: var(--border);
        }}

        /* Liste de commandes numérotée */
        .liste-commandes {{
            list-style: none;
            padding: 0;
            counter-reset: cmd;
        }}
        .liste-commandes li {{
            counter-increment: cmd;
            display: flex;
            align-items: baseline;
            gap: 0.5rem;
            padding: 0.25rem 0;
            font-family: 'Fira Code', monospace;
            font-size: 0.82rem;
            color: var(--text-secondary);
        }}
        .liste-commandes li::before {{
            content: counter(cmd, decimal-leading-zero);
            font-size: 0.72rem;
            color: var(--text-dim);
            min-width: 1.5rem;
            text-align: right;
            flex-shrink: 0;
        }}

        /* Blocs terminal SSH */
        .terminal-bloc {{
            border-radius: var(--radius);
            overflow: hidden;
            border: 1px solid var(--border);
        }}
        .terminal-header {{
            background: #2a2f3a;
            padding: 0.35rem 0.75rem;
            display: flex;
            align-items: center;
            gap: 0.4rem;
            border-bottom: 1px solid #3a404e;
        }}
        .terminal-dot {{
            width: 8px; height: 8px;
            border-radius: 50%;
        }}
        .dot-rouge  {{ background: #ff5f57; }}
        .dot-orange {{ background: #ffbd2e; }}
        .dot-vert   {{ background: #28c840; }}
        .terminal-label {{
            margin-left: auto;
            font-family: 'Fira Code', monospace;
            font-size: 0.62rem;
            color: #8a92a8;
        }}
        pre.terminal-pre {{
            background: var(--bg-terminal);
            padding: 0.85rem;
            font-family: 'Fira Code', monospace;
            font-size: 0.82rem;
            line-height: 1.6;
            overflow-x: auto;
            overflow-y: auto;
            max-height: 220px;
            white-space: pre-wrap;
            word-break: break-all;
            color: #86efac;
            margin: 0;
        }}
        pre.terminal-pre.erreur {{
            color: var(--echec);
        }}
        pre.terminal-pre em {{
            font-style: normal;
            color: var(--text-dim);
        }}

        /* ════════════════════════════════════
           MESSAGE VIDE / FOOTER
        ════════════════════════════════════ */
        .message-vide {{
            text-align: center;
            color: var(--text-dim);
            padding: 4rem 2rem;
            font-size: 0.9rem;
            background: var(--bg-surface);
        }}

        footer {{
            margin-top: 3.5rem;
            padding-top: 1.25rem;
            border-top: 1px solid var(--border);
            display: flex;
            justify-content: space-between;
            align-items: center;
            flex-wrap: wrap;
            gap: 0.5rem;
        }}
        .footer-gauche {{
            font-size: 0.85rem;
            color: var(--text-dim);
        }}
        .footer-gauche strong {{
            color: var(--text-secondary);
            font-weight: 500;
        }}
        .footer-droite {{
            font-family: 'Fira Code', monospace;
            font-size: 0.8rem;
            color: var(--text-dim);
        }}

        /* ════════════════════════════════════
           RESPONSIVE
        ════════════════════════════════════ */
        @media (max-width: 700px) {{
            body {{ padding: 1.25rem 0.75rem 3rem; }}

            header {{ flex-direction: column; align-items: flex-start; }}
            .header-droite {{ text-align: left; }}

            .stats-grille {{
                grid-template-columns: repeat(2, 1fr);
            }}

            .details-contenu {{
                grid-template-columns: 1fr;
            }}

            .groupe-filtre input {{ width: 100px; }}

            footer {{ flex-direction: column; align-items: flex-start; }}
        }}

        @media (max-width: 480px) {{
            .stats-grille {{ grid-template-columns: 1fr 1fr; }}
        }}
    </style>
</head>
<body>
<div class="page">

<!-- ══ HEADER ══ -->
<header>
    <div class="header-gauche">
        <div class="logo">
            <span class="logo-texte">Auto<span>-Deploy</span><sup class="logo-version">v1.0</sup></span>
        </div>
        <p class="header-sous-titre">Rapport de déploiements réseau automatisés</p>
    </div>
    <div class="header-droite">
        <div class="header-meta">
            <span>⏱ Généré le &nbsp;<strong>{date_generation}</strong></span><br>
            <span>◆ {stats['total']} entrée(s) &nbsp;·&nbsp; {stats['succes']} succès &nbsp;·&nbsp; {stats['echecs']} échec(s)</span>
        </div>
    </div>
</header>

<!-- ══ STATISTIQUES ══ -->
<div class="stats-grille">
    <div class="stat-carte carte-total">
        <span class="stat-icone">▸ déploiements</span>
        <span class="chiffre total">{stats['total']}</span>
        <span class="libelle">Total</span>
    </div>
    <div class="stat-carte carte-succes">
        <span class="stat-icone">▸ réussis</span>
        <span class="chiffre succes">{stats['succes']}</span>
        <span class="libelle">Succès</span>
    </div>
    <div class="stat-carte carte-echec">
        <span class="stat-icone">▸ échoués</span>
        <span class="chiffre echec">{stats['echecs']}</span>
        <span class="libelle">Échecs</span>
    </div>
    <div class="stat-carte carte-taux">
        <span class="stat-icone">▸ réussite</span>
        <span class="chiffre taux">{stats['taux']}%</span>
        <span class="libelle">Taux</span>
    </div>
</div>

<!-- ══ FILTRES ══ -->
<div class="filtres-conteneur">
    <p class="filtres-titre">◆ Filtres</p>
    <div class="filtres">
        <div class="groupe-filtre">
            <label for="filtre-statut">Statut</label>
            <div class="sep"></div>
            <select id="filtre-statut" onchange="filtrer()">
                <option value="">Tous</option>
                <option value="succes">Succès</option>
                <option value="echec">Échecs</option>
            </select>
        </div>
        <div class="groupe-filtre">
            <label for="filtre-equipement">Équipement</label>
            <div class="sep"></div>
            <select id="filtre-equipement" onchange="filtrer()">
                {options_equipements}
            </select>
        </div>
        <div class="groupe-filtre">
            <label for="filtre-recherche">Recherche</label>
            <div class="sep"></div>
            <input type="text" id="filtre-recherche" placeholder="IP, date, nom…" oninput="filtrer()">
        </div>
    </div>
</div>

<!-- ══ TABLEAU ══ -->
<div class="section-titre">
    <h2>Historique</h2>
    <div class="trait"></div>
    <span class="compteur" id="compteur-lignes">{stats['total']} entrée(s)</span>
</div>

<div class="conteneur-tableau">
    {message_vide}
    <table id="tableau-logs">
        <thead>
            <tr>
                <th>⏱ Date / Heure</th>
                <th>Équipement</th>
                <th>@ IP</th>
                <th>Type</th>
                <th>● Statut</th>
                <th style="text-align:center">▸ Cmds</th>
                <th style="text-align:center; width:48px"></th>
            </tr>
        </thead>
        <tbody>
            {lignes_tableau}
        </tbody>
    </table>
</div>

<!-- ══ FOOTER ══ -->
<footer>
    <div class="footer-gauche">
        <strong>Auto-Deploy v1.0</strong> &nbsp;—&nbsp; Projet BUT R&amp;T &nbsp;—&nbsp; IUT de Béziers
    </div>
    <div class="footer-droite">rapport généré le {date_generation}</div>
</footer>

</div><!-- /page -->

<script>
    /* ──────────────────────────────────────────
       Dépliage des détails avec animation max-height
    ────────────────────────────────────────── */
    function basculerDetails(index) {{
        var ligne    = document.getElementById("ligne-" + index);
        var wrapper  = document.getElementById("wrapper-" + index);
        var icone    = document.getElementById("toggle-" + index);

        var estOuvert = wrapper.classList.contains("ouvert");

        if (estOuvert) {{
            wrapper.classList.remove("ouvert");
            ligne.classList.remove("ouverte");
        }} else {{
            wrapper.classList.add("ouvert");
            ligne.classList.add("ouverte");
        }}
    }}

    /* ──────────────────────────────────────────
       Filtrage des lignes
    ────────────────────────────────────────── */
    function filtrer() {{
        var filtreStatut     = document.getElementById("filtre-statut").value.toLowerCase();
        var filtreEquipement = document.getElementById("filtre-equipement").value.toLowerCase();
        var filtreRecherche  = document.getElementById("filtre-recherche").value.toLowerCase();

        var lignesPrincipales = document.querySelectorAll("tr.ligne-principale");
        var visibles = 0;

        lignesPrincipales.forEach(function(ligne) {{
            var statut     = ligne.getAttribute("data-statut").toLowerCase();
            var equipement = ligne.getAttribute("data-equipement").toLowerCase();
            var texte      = ligne.textContent.toLowerCase();

            var ok = (!filtreStatut     || statut === filtreStatut)
                  && (!filtreEquipement || equipement === filtreEquipement)
                  && (!filtreRecherche  || texte.includes(filtreRecherche));

            var index   = ligne.getAttribute("data-index");
            var wrapper = document.getElementById("wrapper-" + index);

            if (ok) {{
                ligne.style.display = "";
                visibles++;
            }} else {{
                ligne.style.display = "none";
                /* Referme les détails si la ligne est masquée */
                if (wrapper) {{
                    wrapper.classList.remove("ouvert");
                    ligne.classList.remove("ouverte");
                }}
            }}
        }});

        /* Met à jour le compteur */
        var compteur = document.getElementById("compteur-lignes");
        if (compteur) {{
            compteur.textContent = visibles + " entrée(s)";
        }}
    }}
</script>

</body>
</html>"""


# ─────────────────────────────────────────────
# Point d'entrée principal
# ─────────────────────────────────────────────

def main():
    print("=" * 46)
    print("   Generation du Rapport HTML")
    print("         generer_rapport.py")
    print("=" * 46)
    print()

    os.makedirs(config.DOSSIER_RAPPORTS, exist_ok=True)

    # Chargement de tous les logs
    print("Chargement des logs XML...")
    logs = charger_tous_les_logs(config.DOSSIER_LOGS)
    print(f"  {len(logs)} log(s) trouvé(s).\n")

    # Calcul des statistiques
    stats = calculer_stats(logs)

    # Génération du HTML
    date_generation = utils.horodatage()
    contenu_html    = generer_html(logs, stats, date_generation)

    # Nom du fichier rapport avec horodatage
    nom_rapport = f"rapport_{utils.horodatage_fichier()}.html"
    chemin_rapport = os.path.join(config.DOSSIER_RAPPORTS, nom_rapport)

    try:
        with open(chemin_rapport, "w", encoding="utf-8") as f:
            f.write(contenu_html)
        print(f"Rapport genere : rapports/{nom_rapport}")
        print(f"  Total    : {stats['total']} entree(s)")
        print(f"  Succes   : {stats['succes']}")
        print(f"  Echecs   : {stats['echecs']}")
        print(f"  Reussite : {stats['taux']}%")
        return chemin_rapport
    except OSError as e:
        print(f"[ERREUR] Impossible d'ecrire le rapport : {e}")
        return None


if __name__ == "__main__":
    main()
