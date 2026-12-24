---
name: verify
description: Projet dbt_migration_tools (dbt-portable) uniquement. Vérifie un changement pour de vrai, en convertissant et en construisant le projet d'exemple sur les moteurs, en plus des tests. À utiliser avant de dire qu'un changement de code est fini, avant de proposer un commit, ou quand l'utilisateur demande « vérifie », « ça marche ? ».
---

# Vérifier un changement

Des tests verts ne suffisent pas : l'outil doit convertir un vrai projet, et les tables doivent être les mêmes.

1. **Environnement.** Le premier `dbt` du `PATH` est la v1 avec les adaptateurs. Sinon trois tests de
   `test_probe_offline.py` échouent : corriger le `PATH`, pas le code.
2. **Contrôles, ensemble** (ils sont indépendants) :
   `python -m pytest -q`, `ruff check .`, `mypy dbt_portable`,
   `bandit -q -r dbt_portable -c pyproject.toml`, `openspec validate --all --strict`.
3. **Le vrai projet**, hors campagne : `python conformance/project.py duckdb postgres`, puis, ensemble,
   `python conformance/project.py clickhouse` et `python conformance/project.py trino`. Il convertit
   `examples/fuel`, le construit deux fois et compare chaque table à celles de BigQuery, déjà enregistrées.
   `memory limit exceeded` (code 241) sur ClickHouse n'est pas une valeur fausse : le relancer seul.
   Si `coexist` a changé : la même commande avec `--coexist`.
4. **Si une règle, un cas ou une équivalence a changé** : `/mesurer-sens`. Il faut 0 valeur fausse.
5. **Lire le SQL écrit** pour le cas à l'origine du changement, avec `dbt-portable migrate --dry-run`.

Rendre le résultat de chaque étape, avec la sortie de ce qui échoue. Dire ce qui n'a pas été exécuté
et pourquoi. Moteurs éteints : proposer `conformance/engines.sh`, ne pas conclure sans eux.

Jamais depuis ce skill : `--bigquery`, un commit, un push.
