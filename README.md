# Bibi — FreqAI + Revolut X, 9 € fictifs

Robot de recherche et de simulation uniquement. Aucun identifiant Revolut, aucune clé, aucune connexion à un portefeuille réel, aucun appel ChatGPT/OpenAI et aucune fonction d'ordre. Code publié pour validation indépendante. Les données de marché publiques et le portefeuille fictif sont enregistrés dans state.json.

## Fonctionnement

- L'API publique Revolut X (région EEA) fournit la configuration des paires et leurs cotations en une requête chacune. Toutes les paires renvoyées sont examinées. La simulation utilise seulement les paires EUR actives, hors stablecoins, avec volume ≥ 10 000 € et spread ≤ 0,30 %. Les six plus liquides sont retenues pour la modélisation.
- Le robot interroge 40 jours de bougies horaires clôturées, au maximum 960 par requête (l'API publique limite l'historique à 1 000).
- Le modèle est le véritable module FreqAI LightGBMRegressor.fit issu de Freqtrade 2026.11. Il est appelé via un adaptateur autonome de l'interface d'entraînement. Le moteur de portefeuille et les fonctionnalités sont indépendants du bot complet de Freqtrade pour éviter sa dépendance à un exchange CCXT non pris en charge.
- L'objectif de régression est le rendement à six heures. Un découpage chronologique, avec embargo de six heures, écarte les fuites de cible. Achat fictif uniquement si la validation est positive après coûts, cinq signaux de validation au minimum, et prévision supérieure aux coûts estimés avec une marge de 0,40 %. Les observations de validation à horizon glissant peuvent être corrélées. Ce filtre n'est pas une preuve de rentabilité.
- Frais hypothétiques de 0,10 % par côté, glissement de prix hypothétique de 0,05 % par côté, achat à l'ask et vente au bid. Capital initial 9 €, une seule position limitée à 50 % des liquidités, stop de position -2,5 %, prise de profits +4 %, sortie à 24 h, arrêt des entrées en cas de perte maximale de 5 % depuis un plus-haut du portefeuille. Des écarts de prix peuvent dépasser les seuils.
- Entraînement au plus une fois par nouvelle bougie horaire lorsque le portefeuille est liquide. Les sorties sont contrôlées également à chaque cycle. Les signaux et résultats sont purement indicatifs.

## Installation et mise en service

Sur un ordinateur avec Python 3.12 :

    python -m pip install -r requirements.txt
    python -m unittest -v test_bibi.py
    python bibi.py

Le fichier .github/workflows/paper.yml configure une exécution toutes les 30 minutes (17 et 47 de chaque heure en UTC) sur les runners standard GitHub Actions, puis enregistre le solde fictif. Sur un nouveau dépôt GitHub public, activer Actions, autoriser la mise à jour des fichiers par le workflow avec le jeton automatique du dépôt si nécessaire, et déclencher la première exécution manuelle. Lire le résultat dans Actions et state.json. Ne jamais ajouter de secret Revolut, de clé API ou de solde réel.

Le service GitHub Actions standard est gratuit pour les dépôts publics, sous réserve de ses règles et quotas. Le calendrier s'exécute jour et nuit mais sans garantie d'heure exacte ou de disponibilité continue; les tâches peuvent être retardées ou ignorées. Aucune exécution ChatGPT planifiée. Désactiver le workflow pour arrêter la simulation.

## Vérification

Les résultats du premier test historique FreqAI se trouvent dans freqai-test.json et ceux du test avec un moteur local de substitution uniquement dans offline-test.json. Ce dernier ne peut être utilisé pour une exécution planifiée. Le premier cycle prospectif est enregistré dans state.json. Les stratégies sont expérimentales et aucune performance future n'est garantie.
