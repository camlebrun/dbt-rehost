## 1. Find

- [x] 1.1 Cause: `_arrows` watched two operators, and none inside a call
- [x] 1.2 Run the operators of Postgres on each target

## 2. Warn

- [x] 2.1 Tests of each silent operator, and the detection
- [x] 2.2 The suite passes

## 3. Prove

- [x] 3.1 Every model of the example that fails on DuckDB has its line warned
- [x] 3.2 Checks of `verify`. `pairs.py` wasn't run again: the stored pairs still match the rules
