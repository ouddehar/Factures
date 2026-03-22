# Extracteur de Factures — Deploiement Railway

## Deploiement en 5 minutes

### Etape 1 — Creer un compte Railway
1. Allez sur https://railway.app
2. Cliquez "Login" → "Login with GitHub"
3. Creez un compte GitHub si vous n'en avez pas (gratuit)

### Etape 2 — Creer un nouveau projet
1. Dans Railway → cliquez "New Project"
2. Choisissez "Deploy from GitHub repo"
3. Cliquez "Configure GitHub App" → autorisez Railway
4. Selectionnez votre repository (ou creez-en un nouveau)

### Etape 3 — Uploader les fichiers
Option A — Via GitHub Desktop (recommande) :
1. Telechargez GitHub Desktop : https://desktop.github.com
2. Creez un nouveau repository
3. Copiez tous les fichiers de ce dossier dans le repo
4. Commit + Push

Option B — Via GitHub.com :
1. Allez sur github.com → "New repository"
2. Uploadez tous les fichiers un par un

### Etape 4 — Configurer les variables d'environnement
Dans Railway → votre projet → "Variables" :
- APP_PASSWORD = votre_mot_de_passe_choisi (ex: CPC2026!)
- SECRET_KEY = une_chaine_aleatoire (ex: abc123xyz789)

### Etape 5 — Obtenir votre URL
Dans Railway → "Settings" → "Domains" → "Generate Domain"
Vous obtenez une URL comme : https://factures-xxx.railway.app

### Etape 6 — Ajouter sur iPhone
1. Ouvrez l'URL dans Safari sur iPhone
2. Entrez votre mot de passe d'acces
3. Icone Partager → "Sur l'ecran d'accueil"

## Structure des fichiers
- server.py          : serveur Flask principal
- templates/index.html : interface iPhone
- requirements.txt   : dependances Python
- Procfile           : commande de demarrage
- railway.toml       : configuration Railway
- runtime.txt        : version Python

## Securite
- L'app est protegee par un mot de passe (APP_PASSWORD)
- Le mot de passe Gmail n'est jamais sauvegarde sur le serveur
- Il doit etre entre a chaque session
