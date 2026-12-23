# Bibi V2 · six portefeuilles fictifs

**[Ouvrir le tableau de bord](DASHBOARD.md)** · [Vérifier le dernier passage](https://github.com/vincennes44b-bit/-bibi-trading/actions/workflows/paper.yml)

Six simulations indépendantes de 9 € démarrent au même relevé, soit 54 € fictifs au total. Aucune clé Revolut, aucun portefeuille réel, aucun ordre et aucun appel payant à une IA. Ce dépôt et les résultats sont publics.

## Stratégies

| Portefeuille | Règle d’entrée |
|---|---|
| Original | Logique de sélection V1, relancée à 9 €. FreqAI LightGBM prédit le rendement à six heures. Validation positive après coûts sur au moins cinq signaux, puis prévision supérieure aux coûts estimés d’au moins 0,40 point. |
| Momentum | Hausse d’au moins 0,8 % sur trois heures, progressions à une et douze heures, volume au moins 1,2 fois sa moyenne précédente sur 24 heures. |
| Rebond | Baisse de plus de 1 % sur douze heures, RSI précédent sur quatorze rendements inférieur à 33, reprise horaire d’au moins 0,2 %, volume au moins égal à 70 % de la moyenne. |
| Flow | Au moins 60 % du montant affiché côté acheteur sur les dix premiers niveaux par côté et 58 % des montants de transactions marqués buy. Au moins cinq transactions dans la fenêtre de 30 minutes, échantillon limité à 100. |
| Fusion | Au moins deux des quatre signaux précédents sur la même paire et volatilité horaire sur 24 h au plus égale à 3,5 %. Priorité au nombre de confirmations, puis à la somme des scores plafonnés. |
| Bitcoin | Achat unique du montant maximal possible en BTC/EUR à l’ouverture, conservation sans stop. |

Momentum et Rebond excluent les volatilités horaires dépassant 5 %. Les signaux peuvent être corrélés. Les seuils restent expérimentaux. La référence Bitcoin est exposée à presque 100 %, les autres stratégies à 50 % au plus à l’entrée. Leurs rendements ne sont donc pas corrigés des écarts de risque.

## Calcul et suivi

Le moteur interroge les données publiques Revolut X pour la région EEA. Il retient les six paires EUR actives les plus liquides après filtrage des stablecoins, volumes sur 24 h sous 10 000 €, écarts acheteur-vendeur au-dessus de 0,30 % et minimums incompatibles. Les six stratégies sont évaluées en parallèle sur les mêmes cotations finales. Le carnet et les transactions sont des observations ponctuelles, sans identification des opérateurs. Une donnée absente ne vaut jamais confirmation.

Original utilise le module LightGBMRegressor.fit de FreqAI avec un adaptateur local. Le modèle est calculé par paire sur un maximum de 960 bougies horaires clôturées. La validation réserve les 20 % les plus récents, séparés de l'entraînement par six heures. Les fenêtres de validation se chevauchent. Un résultat historique favorable ne garantit aucun bénéfice.

Une seule position par portefeuille. Achats au prix vendeur et valorisations au prix acheteur, avec 0,10 % de frais et 0,05 % de glissement hypothétiques dans chaque sens. Hors référence, vente au premier relevé constatant −2,5 % ou +4 % sur la position, ou après 6 h (24 h pour Original). Une baisse de 5 % depuis le sommet du portefeuille suspend les nouvelles entrées et ferme la position au relevé disponible. Les seuils peuvent être dépassés entre deux relevés. Un cours manquant laisse la dernière estimation visible comme périmée. La réduction de risque reste propre à chaque portefeuille.

GitHub Actions lance les tests puis un cycle à 17 et 47 minutes de chaque heure, sur une machine Linux standard du dépôt public. L’horaire est indicatif, des retards ou des omissions sont possibles. Les changements du code déclenchent également le cycle. Les publications de résultats ne le relancent pas. En cas d’échec avant publication, le dernier état validé reste accessible. Vérifier la date du tableau et [les exécutions](https://github.com/vincennes44b-bit/-bibi-trading/actions/workflows/paper.yml). Pour arrêter, désactiver le workflow Bibi paper trading.

Le fichier [state.json](state.json) contient l’archive figée de V1 dans archive_v1, les six journaux, les indicateurs et les 1 500 derniers relevés au maximum. L’historique Git permet de consulter les versions plus anciennes. Les gains sont estimés nets, latents compris. Les premiers relevés ne permettent pas de conclure à la rentabilité.

## Vérification locale

Avec Python 3.12 depuis ce dépôt, utiliser un état de test dans un répertoire séparé.

    python -m pip install -r requirements.txt
    python -m unittest -v
    mkdir -p essai
    python bibi.py --state essai/state.json

Les tests hors réseau couvrent le portefeuille, le calcul des signaux, l’archivage, le rapport, les données manquantes et une série synthétique de 48 cycles. Les fichiers de test historiques de V1 ne mesurent pas la performance de V2. Ne jamais déposer de clés dans ce dépôt public.
