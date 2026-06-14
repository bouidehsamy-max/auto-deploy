# Auto-Deploy — Outil d'auto-déploiement de configurations réseau

Projet personnel BUT R&T 1ère année — IUT de Béziers  
Compétences visées : UE3 "Programmer" (Python, XML, scripting réseau)

---

## Description

Auto-Deploy est un outil en ligne de commande qui automatise le déploiement de configurations sur des équipements réseau (routeurs, switches Cisco). Les configurations sont stockées en XML, envoyées via SSH, et chaque déploiement est journalisé. Un rapport HTML interactif peut être généré à tout moment.

**Fonctionnalités :**
- Déploiement de configurations sur plusieurs équipements en une commande
- Vérification post-déploiement (recherche de mots-clés dans la sortie SSH)
- Journalisation complète en XML (date, commandes, sortie, statut)
- Rapport HTML statique avec tableau filtrable et détails dépliables
- Mode simulation (aucun équipement nécessaire pour tester)

---

## Prérequis

- Python 3.9 ou supérieur (aucune installation de paquet supplémentaire)
- Commande `ssh` disponible dans le terminal (Linux/macOS natif ; Windows : Git Bash ou OpenSSH activé)
- Accès SSH aux équipements réseau (si `MODE_SIMULATION = False`)
- Git (optionnel, pour la gestion des versions)

---

## Installation

```bash
# Cloner le dépôt
git clone <url-du-depot>
cd auto-deploy
```

Les dossiers `logs/` et `rapports/` sont créés automatiquement au premier lancement.

---

## Configuration

### Activer/désactiver le mode simulation

Ouvrir `config.py` et modifier :

```python
MODE_SIMULATION = True   # Simulation (pas de SSH réel)
MODE_SIMULATION = False  # Connexion SSH réelle
```

### Ajouter un nouvel équipement

Créer un fichier XML dans le dossier `configs/`, en suivant ce modèle :

```xml
<?xml version="1.0" encoding="UTF-8"?>
<equipement>
    <nom>Mon-Equipement</nom>
    <ip>192.168.1.10</ip>
    <type>routeur</type>
    <utilisateur>admin</utilisateur>
    <description>Description courte</description>
    <commandes>
        <commande ordre="1">enable</commande>
        <commande ordre="2">configure terminal</commande>
        <!-- ... autres commandes ... -->
        <commande ordre="N">end</commande>
    </commandes>
    <verification>
        <commande_verif>show running-config</commande_verif>
        <mot_cle_attendu>mot-clé-à-chercher</mot_cle_attendu>
    </verification>
</equipement>
```

Les commandes sont envoyées dans l'ordre défini par l'attribut `ordre`.

---

## Utilisation

### Déployer des configurations

```bash
python deploy.py
```

Le script affiche la liste des équipements disponibles et demande votre choix :

```
[1] routeur-labo.xml
[2] switch-labo.xml
[tous] Déployer tous les équipements
[q]    Quitter

Votre choix : tous
```

### Vérifier tous les équipements

```bash
python verifier.py
```

### Vérifier un équipement précis

```bash
python verifier.py configs/routeur-labo.xml
```

### Générer le rapport HTML

```bash
python generer_rapport.py
```

Le rapport est créé dans `rapports/rapport_AAAAMMJJ_HHMMSS.html`.  
Ouvrez-le directement dans un navigateur web.

---

## Structure du projet

```
auto-deploy/
├── configs/                  # Fichiers XML de configuration des équipements
│   ├── routeur-labo.xml      # Exemple : routeur Cisco
│   └── switch-labo.xml       # Exemple : switch avec VLANs
├── logs/                     # Logs XML générés automatiquement (ignorés par Git)
├── rapports/                 # Rapports HTML générés (ignorés par Git)
├── config.py                 # Variables globales (chemins, timeout, mode simulation)
├── utils.py                  # Fonctions partagées (parsing XML, logs, horodatage)
├── deploy.py                 # Script de déploiement principal
├── verifier.py               # Script de vérification post-déploiement
├── generer_rapport.py        # Générateur de rapport HTML
├── .gitignore                # Exclusions Git
└── README.md                 # Cette documentation
```

---

## Exemple de workflow complet

```bash
# 1. Modifier la configuration d'un équipement
nano configs/routeur-labo.xml

# 2. Commiter la modification dans Git
git add configs/routeur-labo.xml
git commit -m "Ajout route statique vers réseau 10.0.0.0/8"

# 3. Déployer la configuration
python deploy.py
# → Choisir "1" pour le routeur, ou "tous"

# 4. Vérifier que la config est bien appliquée
python verifier.py configs/routeur-labo.xml

# 5. Générer le rapport HTML pour tracer l'historique
python generer_rapport.py

# 6. Ouvrir le rapport dans le navigateur
start rapports/rapport_*.html     # Windows
open rapports/rapport_*.html      # macOS
xdg-open rapports/rapport_*.html  # Linux
```

---

## Format des logs XML

Chaque déploiement génère un fichier dans `logs/` au format :

```
deploy_NomEquipement_AAAAMMJJ_HHMMSS.xml
verif_NomEquipement_AAAAMMJJ_HHMMSS.xml
```

Exemple de contenu :

```xml
<?xml version="1.0" encoding="UTF-8"?>
<log_deploiement>
    <horodatage>2026-06-14 14:30:22</horodatage>
    <equipement>Routeur-Labo</equipement>
    <ip>192.168.1.1</ip>
    <statut>succes</statut>
    <nb_commandes>10</nb_commandes>
    <simulation>oui</simulation>
    <commandes_executees>
        <commande ordre="1">enable</commande>
        ...
    </commandes_executees>
    <sortie>...</sortie>
    <erreurs></erreurs>
</log_deploiement>
```

---

## Langages et technologies utilisés

| Technologie | Usage |
|-------------|-------|
| Python 3    | Scripts de déploiement, parsing XML, génération HTML |
| XML         | Stockage des configurations et des logs |
| HTML/CSS/JS | Rapport de déploiement (fichier statique) |
| SSH         | Connexion aux équipements réseau (via `subprocess`) |
| Git         | Versionnement des configurations |

Aucune dépendance externe — uniquement la bibliothèque standard Python.
