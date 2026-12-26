# Bibi Terminal

Un terminal local unique d'analyse quantitative. **Lecture seule : aucun portefeuille fictif, aucun ordre, aucun accès aux comptes.** Les workflows historiques de simulation sont arrêtés. Les anciens états V2, X9 et X10 sont conservés à titre d'archive, sans nouvelle simulation.

## Lancer sur PC Windows

1. Installer Python **3.12** depuis https://www.python.org/downloads/ avec le lanceur Python `py`.
2. Télécharger le dépôt, décompresser dans un dossier et double-cliquer sur **Lancer-Bibi.bat**.
3. Le navigateur ouvre automatiquement le terminal local à `http://127.0.0.1:8765`. Laisser la fenêtre du programme ouverte. Pour arrêter, fermer cette fenêtre ou appuyer sur Ctrl+C.

Le premier lancement installe les dépendances dans un environnement isolé `.bibi-venv` (plusieurs centaines de Mo et quelques minutes possibles). Les suivants réutilisent cet environnement. Aucun compte de trading ni clé d'API requis pour les sources publiques. Sur macOS/Linux : `sh Lancer-Bibi.sh`.

Installation manuelle, si nécessaire :

    python -m pip install -r requirements-terminal.txt
    python bibi.py

## Un seul écran

- **Crypto :** Revolut X, cotations acheteur/vendeur et volume, chandeliers horaires clôturés, bandes GS Quant, RSI, volatilité EWMA, quantile de risque historique à six heures. L'affichage se rafraîchit environ toutes les 9 secondes pour les cotations ; les modèles et les scans ont des caches et des cadences distinctes.
- **Convergence quantitative :** vrai modèle FreqAI LightGBM, validation chronologique après frais hypothétiques, momentum, rebond, flux du carnet et transactions, contrôles de risque GS Quant. Un signal n'est pas une instruction d'achat ; une validation historique positive ne garantit pas de résultat futur.
- **Actions et options :** SanDisk, Applied Materials, AMD, Nvidia, Broadcom, Goldman Sachs. Données publiques Yahoo Finance via yfinance (usage personnel, source non officielle, délai et indisponibilité possibles). Bougies cinq minutes, échéances disponibles, calls/puts, prix bid/ask, volatilité implicite, volume et date de dernière transaction. Les données actions sont demandées environ une fois par minute, les chaînes d'options toutes les 90 secondes quand leur écran est sélectionné. Ce ne sont pas des cotations XTB certifiées en temps réel.
- **Solana :** découverte X9 et filtres RugCheck historiques en observation, sans négociation de microcapitalisations.
- **Fraîcheur :** date de marché et état des sources visibles. Un échec ne produit aucune donnée inventée, et une dernière valeur conservée est signalée comme périmée. Les marchés fermés affichent le dernier cours disponible.

Le serveur écoute uniquement sur 127.0.0.1. Il n'expose aucune route d'écriture sur un compte. Les cotations et historiques demandés ne sont pas publiés sur GitHub. Le bouton Actualiser respecte les caches pour ne pas saturer les API.

## Sources et limites

- Goldman Sachs GS Quant (2.5.1) : calculs locaux, pas d'accès à Marquee.
- Freqtrade/FreqAI (2026.11) : estimation expérimentale pour les cryptomonnaies uniquement.
- Revolut X public, GeckoTerminal, DexScreener, RugCheck : lecture seule.
- Yahoo Finance via yfinance : usage personnel, pas un flux boursier certifié. Aucun connecteur d'ordres XTB, Revolut ou Monid activé.

Les sorties de modèle ne constituent pas une recommandation personnelle d'investissement. Le code historique est conservé pour reproductibilité, mais la commande `python bibi.py` lance le terminal et ne réalise aucune simulation. Vérifier les dates et les états de source avant d'interpréter les chiffres.

    python -m unittest -v

Les résultats des anciens robots restent consultables dans `state.json` et dans `x9/`. Ils ne constituent pas le capital du terminal.
