---
name: mesurer-sens
description: Projet dbt_migration_tools (dbt-portable) uniquement. Mesure les conversions entre dialectes (20 sens, ou un seul) et rend le tableau des taux, des valeurs fausses et de ce qui reste sous 95 %. À utiliser après un changement de règle, d'équivalence ou de cas, ou quand l'utilisateur demande « le tableau des sens », « où en est-on », « relance la campagne ».
---

# Mesurer les sens

Argument facultatif : `SOURCE TARGET` pour un seul sens. Sans argument : les 20.

1. **Vérifier l'environnement.** `dbt --version` doit donner la v1 avec les adaptateurs ; sinon, corriger
   le `PATH`. `docker ps` doit montrer `dbtp-trino`, `dbtp-clickhouse` et `dbtp-postgres` ; sinon,
   proposer `conformance/engines.sh`. Aucune autre campagne ne doit tourner (`pgrep -f conformance/pairs.py`).
2. **Un seul sens** : `python conformance/pairs.py SOURCE TARGET --details`. S'arrêter là.
3. **Les 20**, en arrière-plan, dans cet ordre : `python conformance/equivalents.py`, puis
   `python conformance/pairs.py`. Garder avant une copie de `conformance/evidence_pairs.json` pour comparer.
   Ne modifier aucune règle pendant ce temps.
4. **Rendre**, à partir de `conformance/evidence_pairs.json` :
   - les valeurs fausses d'abord, une par une avec le SQL écrit. Le but est 0 ;
   - le tableau des sens : taux avec types, SQL de l'outil et SQL naturel, nombre de cas manquants pour 95 % ;
   - ce qui a changé depuis la copie : cas gagnés, cas perdus.
5. **Vérifier** : `python -m pytest -q tests/test_pairs.py tests/test_chain.py`.

Ne jamais lancer `run.py --bigquery` ni committer depuis ce skill : demander.
