# TCGA-Lung dataset package

The intended final Kaggle Dataset is `dinhtri950/dataset-wsi-luad-lusc`. See
[`UPLOAD_PLAN.md`](UPLOAD_PLAN.md) for the single-Dataset workflow and
[`KAGGLE_IMPORT_GUIDE.md`](KAGGLE_IMPORT_GUIDE.md) for Kaggle instructions. The
13-Dataset batch uploader is a legacy workflow.

## Dataset contents

| Split | LUAD | LUSC | Total |
|---|---:|---:|---:|
| Train | 63 | 63 | 126 |
| Validation | 15 | 15 | 30 |
| Test | 40 | 40 | 80 |
| **Selected** | **118** | **118** | **236** |

The test set is 80 patients, balanced as 40 LUAD and 40 LUSC. Train has 63 patients per class and validation has 15 per class. The GDC file sizes in the current manifest sum to **189.67 GB**, leaving about **10.33 GB** below Kaggle's 200 GB per-dataset limit.

## Leakage controls

- One primary diagnostic WSI (`sample_type_code=01`) per patient.
- Patient IDs are unique across all splits.
- TSS codes are mapped to GDC source-site names before assigning splits.
- Test sites: Asterand and Johns Hopkins (28 patients/class from Asterand, 12/class from Johns Hopkins).
- Validation sites: International Genomics Consortium (8/class) and Prince Charles Hospital (7/class).
- Train uses other source sites. No source site is shared across train, validation and test.
- Select models using validation. Keep test sealed until final evaluation.

The source-site mapping is based on the [GDC TCGA Tissue Source Site code table](https://gdc.cancer.gov/resources-tcga-users/tcga-code-tables/tissue-source-site-codes). TSS denotes tissue source site; scanner/digitization-site metadata is not present in the supplied files.

## Files

- `DATASET_MANIFEST.csv`: canonical row-per-WSI table with label, split, patient, source site, GDC file ID/name, MD5, size and metadata.
- `manifests/LUAD/` and `manifests/LUSC/`: per-class and per-split GDC download manifests.
- `SITE_SPLIT_AUDIT.csv`: patient counts by source site and split.
- `TCGA_TSS_site_map.csv`: mapping used for site grouping.
- `TCGA_Lung_patient_splits.csv`: patient-level split audit.
- `WSI_selection_118.csv`: selected file and size list.
- `source/`: copies of the original GDC manifests, metadata JSON, file JSON and TSV tables used by the builder.
- `prepare_dataset.py`: deterministic builder; run from the project folder with `py -3 .\dataset\prepare_dataset.py --seed 2026`.
- `KAGGLE_REMOTE_FILES.csv` and `KAGGLE_REMOTE_URLS.txt`: 26 batched GDC archive URLs for Kaggle's Remote Files importer.
- `KAGGLE_ARCHIVE_CONTENTS.csv` and `KAGGLE_FILE_URLS.csv`: mapping from archives to the 236 individual WSI records and direct GDC URLs.
- `KAGGLE_REMOTE_SMOKE_URL.txt` and `KAGGLE_REMOTE_SMOKE_FILES.csv`: two-file small import to validate GDC archive handling in Kaggle first.
- `KAGGLE_IMPORT_GUIDE.md`: Kaggle import steps and verification instructions.
- `run_kaggle_wsi_single_dataset.py`: downloads one WSI at a time, verifies size/MD5, checkpoints Kaggle upload tokens and publishes one final Dataset version after all manifest files are ready.
- `build_kaggle_wsi_dataset.py`: shared GDC Data Transfer Tool and checksum helpers. Its old one-shot full-cohort staging entry point is disabled.
- `verify_kaggle_wsi.py`: checks file count, class/split counts, file sizes, and optionally MD5 checksums after import.
- `build_kaggle_index.py`: resolves each manifest row to a Kaggle-mounted image path and writes a small index.
- `make_kaggle_split_tree.py`: alternative extractor for an already-imported archive Dataset; checks free space before extraction.

## Download and image QC status

This folder currently contains manifests and metadata; it does **not** contain the `.svs` image files. The `image_qc_status` field is `NOT_DOWNLOADED`. The Kaggle smoke archive was confirmed to contain two `.svs` files; the final 236-image Dataset has not yet been built or uploaded. The direct Kaggle Notebook builder verifies size and MD5 during extraction.

GDC file sizes total 189.67 GB across the selected 236 WSI: train 107.67 GB, validation 20.90 GB and test 61.10 GB. `/tmp` is temporary; the current workflow keeps only one slide there at a time and stores progress metadata in Kaggle. Staged upload-token retention still needs a pilot on the Kaggle account.
