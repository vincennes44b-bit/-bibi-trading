# Bibi X9 · historique archivé

**La simulation autonome X9 est arrêtée.** Son module de découverte et de contrôle RugCheck est désormais appelé en lecture seule par [Bibi X10](../README.md). Le tableau ci-dessous est historique.

[Tableau de bord](DASHBOARD.md) · [Exécutions GitHub](https://github.com/vincennes44b-bit/-bibi-trading/actions/workflows/x9.yml) · [État et devis](state.json)

Capital indépendant de 9 € fictifs. Aucun portefeuille, secret de marché, ordre, modèle payant ou argent réel. Les seules écritures externes du workflow concernent les fichiers de suivi publics du dépôt. Le moteur ne lit aucune position personnelle. Le programme GitHub Actions demande un passage toutes les dix minutes à toute heure. Des passages peuvent être retardés ou omis. Vérifier la date UTC du tableau. Pour arrêter, désactiver uniquement « Bibi X9 Solana paper » dans Actions.

## Règles expérimentales

- Découverte partielle via trois pages GeckoTerminal et les profils DexScreener. Sélection sur adresse exacte de mint. Âge du pool entre une minute et six heures, liquidité ≥ 20 000 USD, volume 5 min ≥ 500 USD, progression sur 5 min entre 0 et 80 %, au moins 10 achats et 3 ventes, plus d’achats que de ventes. Les profils peuvent être promotionnels.
- Contrôle des quatre premiers signaux par volume. Rapport public RugCheck exigé, autorités de création et de gel révoquées, pas de signalement grave ou modéré, ni de réseau d’initiés détecté. Au moins 95 % de liquidité déclarée verrouillée sur le pool retenu. Les dix premiers détenteurs identifiables hors pools doivent détenir moins de 20 %. Ces contrôles restent incomplets et ne prouvent ni destruction des parts ni absence de manipulations.
- Une entrée par passage, deux positions simultanées, 2 € maximum hors frais par entrée et 24 h avant nouvelle tentative sur le même actif après achat ou rejet sur glissement. Liquidités conservées en EUR. Hypothèse USDC à parité USD et conversion sans commission au taux de référence Frankfurter. Pas de portefeuille SOL.
- Jupiter ExactIn sur la taille réelle, devis aller-retour obligatoire avant achat, retour ≥ 94 %, impact absolu annoncé ≤ 3 %, écart au slot RPC inférieur à 220 slots. Deuxième devis après deux secondes au minimum. La simulation retient le moins bon prix, puis décote de 0,5 %. Si le glissement total dépasse 1,5 %, échec simulé avec frais réseau hors pourboire. Une erreur de données ne simule aucun ordre. La profondeur du pool initial est approchée par la moitié de sa liquidité. Le routage Jupiter peut emprunter d’autres pools.
- Frais en SOL par opération réussie de 5 000 lamports de base, priorité estimée au 75e percentile global sur 300 000 unités de calcul (plancher 5 000, repli 10 000 lamports) et pourboire Jito au 75e percentile (plancher 1 000, repli 20 000). Dépôt estimé de 0,00203928 SOL par compte de token, restitué à la sortie. Les devis intègrent les coûts des pools. Les hypothèses ne reproduisent pas les courses entre robots, l’échec en chaîne, les frais exacts par route, ni les blocages de revente.
- Vente au premier relevé observant −20 %, +50 %, recul de 12 % depuis un sommet en gain d’au moins 15 %, ou quatre heures écoulées. Nouvelle tentative après un échec. Aucun prix de sortie garanti. Sans devis, la position reste ouverte et sa valeur est inconnue. La valeur de suivi utilise un seul devis décoté et inclut le dépôt récupérable. Le journal JSON garde 60 événements, les versions Git conservent les relevés.

## Intégration et reproductibilité

Les neuf instantanés ont été récupérés. [build.py](build.py) extrait ou vérifie des éléments des sources figées dans [sources.json](sources.json). Il ne lance aucun code tiers. Le moteur Python indépendant réutilise des conventions et des règles adaptées, sans installation des neuf applications. Aucun rendement du post X n’est présumé.

| Source | Usage ou remplacement |
|---|---|
| Solana Agent Kit | Domaine DexScreener extrait, recherche groupée par adresse |
| Pumpdotfun SDK | Unité des points de base extraite et test de profondeur à produit constant. Pas de trading avant migration sans route Jupiter |
| Warp Solana Trading Bot | Champs des deux autorités extraits du filtre de révocation |
| Freqtrade | Paramètres du stop suiveur extraits et logique réimplémentée |
| ElizaOS | Format des événements et type action, sans serveur Eliza |
| xAI SDK | Interface inspectée, décision locale déterministe sans appel Grok |
| Rug Check MCP | Solsniffer à clé remplacé par RugCheck public |
| Helius SDK | Estimation propriétaire remplacée par les frais récents du RPC Solana |
| Jito searcher-examples | Pas de bundle envoyé, estimation via les pourboires publics Jito |

Depuis ce dossier, Python 3.12 standard suffit. Lancer les tests avec `python3 -m unittest -v`. Pour vérifier à nouveau les neuf sources, exécuter `python3 build.py` dans une copie locale. Pour reproduire un passage, utiliser `python3 run.py` dans une copie séparée, car le programme actualise l’état présent dans le dossier. Les tests utilisent des données synthétiques et ne mesurent aucune rentabilité.

