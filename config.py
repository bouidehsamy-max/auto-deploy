"""
config.py — Variables de configuration globales du projet auto-deploy
"""

import os

# Dossier racine du projet (dossier contenant ce fichier)
DOSSIER_RACINE = os.path.dirname(os.path.abspath(__file__))

# Chemins des dossiers principaux
DOSSIER_CONFIGS  = os.path.join(DOSSIER_RACINE, "configs")
DOSSIER_LOGS     = os.path.join(DOSSIER_RACINE, "logs")
DOSSIER_RAPPORTS = os.path.join(DOSSIER_RACINE, "rapports")
DOSSIER_BACKUPS  = os.path.join(DOSSIER_RACINE, "backups")

# Timeout SSH en secondes
TIMEOUT_SSH = 30
