# Experiment code

One script per experiment when code helps, named after it (`03_call_with_obo.py`). Settings come from `.env` (git-ignored) or the environment; identities from `DefaultAzureCredential` (your Azure CLI sign-in locally).

| Script | Experiment | Purpose |
|---|---|---|
| [00_send_lake_probe.py](00_send_lake_probe.py) | [00](../docs/experiments/00-environment.md) step 19 | Sends 5 rows to the lake-only table `LakeProbe_CL`; needs `azd env get-values > .env` first |
