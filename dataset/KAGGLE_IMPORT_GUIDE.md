# TCGA LUAD/LUSC WSI batch upload

The canonical cohort is 236 diagnostic SVS slides, split by patient and source site: train 63/class, validation 15/class, test 40/class. `BATCH_MANIFEST.csv` maps each slide to a deterministic, <=15 GB batch.

## Kaggle storage layout

The Kaggle CLI treats directories as upload archives. The builder therefore writes a root-level `batch_NN.zip` whose internal paths preserve the requested tree (`train/LUAD/...`, `train/LUSC/...`, `validation/...`, `test/...`). Each batch is a separate private Kaggle Dataset. `DATASET_INDEX.csv` and `BATCH_STATUS.json` are persisted in the private `dinhtri950/tcga-lung-luad-lusc-wsi-index` Dataset.

## Run

1. Publish the latest control package to `dinhtri950/tcga-lung-luad-lusc-control`.
2. Attach it to a Kaggle Notebook, enable Internet, and set secret `KAGGLE_API_TOKEN`.
3. Import `TCGA_Lung_LUAD_LUSC_Kaggle_Build_and_Upload.ipynb`, Save Version, then Run All. Default is one batch per run. Repeat after a successful checkpoint.
4. The runner verifies GDC size/MD5 before creating the archive, waits for Kaggle `ready`, checks the remote archive name/size, then writes the remote index checkpoint. Temporary files are deleted only after those checks.

The run is resumable at batch boundaries: completed batches remain on Kaggle and are reconciled with actual Dataset files on each run. DTT partial downloads can resume after a script failure while the same Kaggle runtime and `/tmp` still exist; a runtime reset clears `/tmp`, so only the incomplete batch must be downloaded again. Each batch Dataset contains the `batch_NN.zip` image archive plus manifest/audit files at the Dataset root. Never delete `/tmp/tcga_lung_wsi_batches` before its batch has `CHECKPOINTED`.

## Storage quota constraint

Separate batch Datasets do not increase aggregate private-dataset quota. On 2026-12-17, the authenticated Kaggle API reported 14,710,642,080 private bytes used (14.711 GB) and 185.289 GB remaining under the 200 GB cap. The WSI manifest totals 189,674,224,845 bytes (189.674 GB), before the index Dataset and safety margin, so the complete upload exceeds current headroom by at least about 4.4 GB. The runner has a quota gate and starts with a one-batch pilot; all batches cannot fit unless enough private storage is freed or the available quota changes. It never changes visibility or deletes existing datasets.
