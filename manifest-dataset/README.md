# Dataset SE374: manifest and download tools

This repository folder contains the manifest and helper tools. The real local payload folder is named **`dataset-se374`**. It will contain exactly the six image folders and four audit CSVs, and will be uploaded as a new Kaggle Dataset with ID **`dinhtri950/dataset-se374`**.

## Metadata files

- `dataset-metadata.json` is preserved for the existing Dataset `dinhtri950/dataset-wsi-luad-lusc`.
- `dataset-se374-metadata.json` describes the new Dataset `dinhtri950/dataset-se374`.
- The ZIP helper copies the new metadata file into the upload folder under Kaggle's required name `dataset-metadata.json`.

The two title/ID pairs are separate JSON objects. Do not put duplicate `title` or `id` keys in one JSON file.

## Expected local payload tree

```text
dataset-se374/
├── train/
│   ├── LUAD/       # 60 SVS
│   └── LUSC/       # 60 SVS
├── validation/
│   ├── LUAD/       # 20 SVS
│   └── LUSC/       # 20 SVS
├── test/
│   ├── LUAD/       # 40 SVS
│   └── LUSC/       # 40 SVS
├── DATASET_MANIFEST.csv
├── SITE_SPLIT_AUDIT.csv
├── TCGA_Lung_patient_splits.csv
└── TCGA_TSS_site_map.csv
```

The repository tools folder also contains `DATASET_MANIFEST.csv`, the site/patient audit sources, eight GDC download manifests under `manifests/`, `build_manifest.py`, `download_wsi.py`, `zip_for_kaggle.py`, and `DATASET_INFO.md`. The ZIP helper includes only the payload tree shown above.

## Before downloading

The last check showed `/dev/sda2` mounted **read-only** at `/media/trind1/New Volume`; it had about 457 GB free. The Linux root filesystem had about 144 GB free, which is less than the 191.878 GB WSI payload. The downloader requires an explicit destination and exits before download if the destination is read-only or has insufficient free space.

After the administrator makes `/dev/sda2` writable, confirm the mount:

```bash
findmnt -no SOURCE,FSTYPE,OPTIONS --target "/media/trind1/New Volume"
df -hT "/media/trind1/New Volume"
```

The mount options must include `rw`. Install the [GDC Data Transfer Tool](https://gdc.cancer.gov/access-data/gdc-data-transfer-tool) 2.3 and make `gdc-client` available on `PATH`.

## Download the real SVS files

```bash
python3 "/home/trind1/dataset-wsi/manifest-dataset/download_wsi.py" \
  --output-root "/media/trind1/New Volume/dataset-se374"
```

The selected GDC files are open-access, so GDC login is not needed. The downloader resumes by validating images already present, downloads one slide at a time, and verifies each file's size and MD5. Partial transfers and temporary per-file manifests stay in the sibling folder `.dataset-se374.gdc_download/`, outside the payload. The payload's `DATASET_MANIFEST.csv` records which images passed byte-size and MD5 checks.

## Verify and create the ZIP

After the downloader reports all 240 files verified, create the archive outside the payload folder:

```bash
mkdir -p "/media/trind1/New Volume/kaggle-upload-dataset-se374"
python3 "/home/trind1/dataset-wsi/manifest-dataset/zip_for_kaggle.py" \
  --dataset-root "/media/trind1/New Volume/dataset-se374" \
  --output "/media/trind1/New Volume/kaggle-upload-dataset-se374/dataset-se374.zip"
```

The ZIP helper checks all image sizes and MD5s, confirms exact split counts and paths, and writes only the payload tree above. It also copies `dataset-se374-metadata.json` beside the ZIP as `dataset-metadata.json`.

## Create the new Kaggle Dataset

The older Dataset `dinhtri950/dataset-wsi-luad-lusc` remains separate. Create the new Dataset **`dinhtri950/dataset-se374`** with the authenticated Kaggle CLI:

```bash
"$HOME/.local/bin/uv" tool run kaggle datasets create \
  -p "/media/trind1/New Volume/kaggle-upload-dataset-se374" \
  --dir-mode skip
```

Keep it **Private**. Kaggle documents that uploaded ZIP archives are extracted on its side with their directory structure preserved ([Kaggle Dataset documentation](https://www.kaggle.com/docs/datasets)). Verify all 240 SVS files and four root CSVs after creation. Future updates to this new slug use `kaggle datasets version`.

## Do not reuse the previous Notebook checkpoint

The existing Kaggle Notebook/checkpoint is for the older 236-SVS Dataset; its `59/240` count means 236 images plus four audit files. The new `dataset-se374` has 240 SVS plus four audit files (244 payload files). Do not reuse that checkpoint for the new Dataset or rerun the old Notebook if you intend to create only `dataset-se374`.
