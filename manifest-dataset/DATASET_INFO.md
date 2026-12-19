# Dataset plan: TCGA LUAD/LUSC WSI, 240 slides

## Kaggle target

- **Dataset ID:** `dinhtri950/dataset-se374`
- **Title:** `dataset-se374`
- **Format:** Aperio `.svs` whole-slide images
- **Source:** open-access diagnostic slides from TCGA-LUAD and TCGA-LUSC in the NCI Genomic Data Commons (GDC)
- **Target visibility:** create the new Kaggle Dataset as private.

## Planned cohort and splits

Each row in `DATASET_MANIFEST.csv` is one distinct GDC slide and one distinct patient. The class label is the TCGA project label, not a pixel-level tumor annotation.

| Split | LUAD | LUSC | Total |
|---|---:|---:|---:|
| Train | 60 | 60 | 120 |
| Validation | 20 | 20 | 40 |
| Test | 40 | 40 | 80 |
| **Total** | **120** | **120** | **240** |

The split builder uses seed `2026`, selects one primary diagnostic WSI per patient, and assigns complete tissue-source sites to a single split. Validation uses International Genomics Consortium and Prince Charles Hospital. Test uses Asterand and Johns Hopkins. Within each held-out site, LUAD and LUSC counts are balanced. Train draws from the remaining sites.

## Exact manifest size estimate

The GDC manifest reports a combined expected SVS size of **191,877,515,061 bytes**, or **191.878 GB** (decimal) / **178.700 GiB**. This is an exact sum of the selected source file sizes; it does not include the small CSV audit files.

| Split | SVS count | Expected size |
|---|---:|---:|
| Train | 120 | 99.802 GB / 92.948 GiB |
| Validation | 40 | 30.978 GB / 28.851 GiB |
| Test | 80 | 61.098 GB / 56.902 GiB |
| **Total** | **240** | **191.878 GB / 178.700 GiB** |

Largest selected slide: **3.139 GB**. Download and ZIP steps need additional working space. The local downloader requires the remaining slide bytes plus the largest pending slide and a 2 GB reserve. The ZIP step needs approximately another 191.9 GB beside the downloaded files.

The user's latest Kaggle Settings snapshot showed 7.26 GB used out of 214.75 GB for private datasets. Adding this manifest's 191.878 GB would use about 199.14 GB total, leaving roughly 15.61 GB against that displayed quota, before any other account storage changes. This is a close quota, so recheck Settings immediately before upload. The old Kaggle Notebook runner has a more conservative hard-coded 200 GB decimal quota gate and may reject this new plan with its 1 GB reserve; do not use that old runner for this package.

## Dataset payload

The Kaggle archive contains exactly 240 SVS files in six split/class folders and four CSV files at the archive root:

```text
train/LUAD/       60 SVS
train/LUSC/       60 SVS
validation/LUAD/  20 SVS
validation/LUSC/  20 SVS
test/LUAD/        40 SVS
test/LUSC/        40 SVS
DATASET_MANIFEST.csv
SITE_SPLIT_AUDIT.csv
TCGA_Lung_patient_splits.csv
TCGA_TSS_site_map.csv
```

The helper scripts, GDC downloader manifests, and this documentation remain in the repository tools folder; they are excluded from the Kaggle ZIP.

## Quality assessment

### Checks that pass at manifest stage

- Exactly 240 distinct GDC UUIDs and 240 distinct patient IDs.
- Exact requested counts: 60/20/40 per class.
- Every selected row is marked `released`, `open`, `SVS`, `Slide Image`, `Diagnostic Slide`, and primary sample type `01` in the supplied GDC metadata.
- No patient occurs in more than one split.
- No TCGA tissue-source site occurs in more than one split.
- The selected source sites have balanced class counts within validation and test.
- The builder records GDC byte sizes and MD5 values for subsequent file verification.

### Checks still required after download

The `.svs` image bytes have **not** been downloaded in this package yet. `image_qc_status` therefore starts as `NOT_DOWNLOADED`. The download and ZIP helpers verify each image's byte size and MD5 against GDC. That establishes file integrity against the source manifest, but it does not replace opening every slide with OpenSlide, checking tissue/artifacts, or review by a qualified pathologist when the research question requires pathology QC.

The site-held-out test design is useful for evaluating generalization across TCGA tissue-source sites. The source manifests do not identify slide scanners, so this design does not establish scanner-held-out validation. TCGA project labels are cohort-level diagnoses; this dataset does not provide tumor-region masks or patch-level labels.

This is a reproducible research cohort design, not a claim of clinical validation or a universal certification. GDC open data must not be used to attempt participant re-identification. See the [GDC data access policy](https://gdc.cancer.gov/access-data/data-access-processes-and-tools) and [GDC analysis policies](https://gdc.cancer.gov/analyze-data/data-analysis-policies).

## Local status

The repository folder `manifest-dataset` contains the manifests and helper scripts; it does not yet contain the 240 SVS images. The actual payload folder is named `dataset-se374` and will contain the six split/class directories plus four root CSV files. The user's `/dev/sda2` volume was last observed mounted read-only. The filesystem must be writable before downloading. The repository's root filesystem had only 144 GB free, less than the cohort size, so do not download the cohort into the repository filesystem.
