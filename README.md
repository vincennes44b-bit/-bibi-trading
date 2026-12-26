# Bibi X10 — moteur unifié

**[Tableau de bord du portefeuille](DASHBOARD.md)** · **[Exécutions GitHub](https://github.com/vincennes44b-bit/-bibi-trading/actions/workflows/paper.yml)**

Un seul portefeuille fictif de 9 €, une seule position longue à la fois, aucun ordre réel, aucun accès aux comptes. Les six historiques V2 restent dans `archive_previous` de `state.json` au premier cycle X10 ; ils ne sont plus alimentés. Le dépôt et ses résultats sont publics.

## Moteur

- **Revolut X** : cotations publiques EEA, volume, carnet et transactions ; contrôles de fraîcheur et de liquidité de V2 conservés.
- **FreqAI/LightGBM** : prévision à six heures, séparation chronologique avec embargo de six heures, validation historique positive après coûts sur au moins cinq signaux. Le modèle doit prévoir au moins 0,40 point de rendement supplémentaire au-delà des frais, du spread et du glissement.
- **Fusion** : l'entrée exige un modèle validé et au moins une famille de confirmation (prix ou flux). Les signaux existants de momentum, rebond et carnet sont réutilisés ; la rotation relative et la rupture après compression sont des expérimentations nouvelles, non des copies de modules X8/X9. Les confirmations de prix corrélées comptent comme une seule famille.
- **GS Quant 2.5.1** : véritable utilisation locale de `std`, `mean`, `exponential_std` de Goldman Sachs. Volatilité horaire sur 24 h et EWMA doivent être au plus 3,5 %. Le quantile historique à 10 % des rendements disjoints à six heures ne doit pas être inférieur à −8 %. Minimum de 40 rendements disjoints. Un mauvais signal ou une donnée indisponible bloque l'entrée. Le score classe le rendement prévu net par unité de risque empirique.
- **Simulation** : six paires EUR liquides maximum (stablecoins exclus), ordre simulé à 50 % du cash au plus, frais 0,10 % et glissement 0,05 % par côté en plus du spread ; stop nominal −2,5 %, prise de profit +4 %, horizon six heures, pause permanente après un repli de portefeuille de 5 % depuis le sommet. Ces seuils ne sont observés qu'aux relevés et peuvent être dépassés.

Les seuils sont expérimentaux et ne garantissent pas la rentabilité. Le modèle et les signaux peuvent être corrélés. La validation historique réutilise des fenêtres de rendement qui se chevauchent ; il faudra une validation chronologique plus longue avant toute conclusion. Les quantiles historiques ne sont pas des probabilités futures.

## Options, dans le même programme

Un modèle Black-Scholes de call européen sans dividendes (valorisation, Greeks, scénarios à différents cours et échéances, probabilité risque-neutre à terme) est disponible avec des **hypothèses entrées manuellement**. Exemple fictif : cours 100, strike 100, 30 jours, volatilité 45 %, taux 4 %, prime 5 par unité.

    python bibi.py --option 100 100 30 0.45 0.04 --premium 5

Ce n'est pas une cotation XTB ni une prédiction. La valorisation réelle peut différer. Les résultats options ne sont jamais traités comme des ordres et ils ne sont pas écrits dans le dépôt. Aucun connecteur XTB, Monid ou Marquee n'est activé. SOL/EUR peut être étudié si la paire répond aux filtres Revolut X. Les modules X8 externes ne sont pas importés.

## Solana : intégration de X9

La découverte GeckoTerminal/DexScreener et les contrôles historiques RugCheck de `x9/run.py` sont repris comme surveillance en lecture seule. Les microcapitalisations ne sont pas négociées, même fictivement : le dernier relevé X9 indépendant indique 1,2852 € sur 9 € au départ. Le workflow X9 autonome est arrêté ; son état et son tableau de bord restent archivés dans `x9/`. X10 n'appelle jamais sa fonction de simulation `trade()`. Le résultat de surveillance apparaît dans le tableau de bord unique, non comme signal d'achat.

## Exécution

    python -m pip install -r requirements.txt
    python -m unittest -v
    mkdir -p essai
    python bibi.py --state essai/state.json

Le workflow historique reste programmé à 17 et 47 minutes de chaque heure. Chaque exécution effectue les tests, un cycle et publie le tableau de bord. La programmation GitHub peut prendre du retard ou sauter des créneaux. En cas d'échec, consulter les logs : le dernier état publié n'est pas une cotation en direct. Aucun frais d'API prévu ; les limites de GitHub et des fournisseurs restent applicables.

Les fichiers V2 `arena.py`, `dashboard.py` et leurs tests sont conservés comme références. Le nouveau moteur utilise la collecte de `arena.py` avec des indicateurs GS Quant. Ne jamais déposer de clés ou d'informations de compte dans ce dépôt public.
