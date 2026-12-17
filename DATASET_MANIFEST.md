# TCGA lung WSI dataset manifest

## Dataset definition

- **Task:** binary whole-slide image classification, TCGA-LUAD vs TCGA-LUSC.
- **Labels:** `LUAD = 0`, `LUSC = 1`; label comes from the GDC project assigned to each case.
- **Files:** open, released `.svs` diagnostic slide images from the supplied GDC manifests.
- **Tumor sample rule:** retain TCGA sample type `01` (primary solid tumor); exclude non-primary sample codes.
- **Patient rule:** one selected WSI per patient. Patient IDs are kept in exactly one split.
- **Institution rule:** map the TSS barcode component to the GDC Tissue Source Site name, then keep each source site in one split only.
- **Seed:** `2026`.

## Split and site allocation

| Split | LUAD | LUSC | Total | Source sites |
|---|---:|---:|---:|---|
| Train | 130 | 130 | 260 | All eligible sites except the validation and test sites |
| Validation | 65 | 65 | 130 | International Genomics Consortium (34/class), Prince Charles Hospital (31/class) |
| Test | 50 | 50 | 100 | Asterand (34/class), Johns Hopkins (16/class) |
| **Total selected** | **245** | **245** | **490** | No source site is shared across splits |

All patients from the validation and test source sites are excluded from train. Extra patients at those held-out sites that were not selected for the exact split counts remain unused. Test patients are not used for training or model selection; select the final model using validation, then evaluate test once.

The site mapping follows the [GDC Tissue Source Site code table](https://gdc.cancer.gov/resources-tcga-users/tcga-code-tables/tissue-source-site-codes). TSS identifies the tissue source site. It does **not** identify the slide scanner. The scanner or image digitization site is not available in the supplied file manifests, so this split supports claims about unseen tissue source sites, not necessarily unseen scanners.

## Files

- `DATASET_MANIFEST.csv`: master table with label, split, patient, source site, GDC file ID/name, MD5, size and metadata fields.
- `LUAD/LUAD_manifest_{train,validation,test}.txt`, `LUSC/LUSC_manifest_{train,validation,test}.txt`: GDC download manifests for each split.
- `LUAD/LUAD_manifest_245.txt`, `LUSC/LUSC_manifest_245.txt`: selected manifests for each class.
- `TCGA_Lung_patient_splits.csv`: patient-level split audit.
- `SITE_SPLIT_AUDIT.csv`: selected patient counts by source site and split.
- `TCGA_TSS_site_map.csv`: TSS code to source-site mapping used by the builder.
- `tao_dataset_manifest.py`: reproducible builder; reads the original full GDC manifests and metadata and regenerates the outputs with a fixed seed.

## Integrity and remaining QC

The builder enforces the requested per-class counts, one WSI per patient, and disjoint patient and source-site sets across train, validation and test. `image_qc_status` is `NOT_DOWNLOADED`: the `.svs` images have not been downloaded, so checksum verification against downloaded files, OpenSlide readability, tissue-content checks and visual pathology QC remain outstanding. The manifest describes files to download; it is not itself the image dataset.

Estimated download size from GDC manifest sizes is about **357.40 GiB**: train 195.46 GiB, validation 90.25 GiB and test 71.69 GiB. Actual required storage should include additional space for extracted patches and intermediate data.

Download a split from PowerShell in this folder after installing `gdc-client`:

```powershell
gdc-client download -m .\LUAD\LUAD_manifest_train.txt -d .\LUAD\WSI\train -n 2 --no-related-files --no-annotations
gdc-client download -m .\LUSC\LUSC_manifest_train.txt -d .\LUSC\WSI\train -n 2 --no-related-files --no-annotations
```

Replace `train` with `validation` or `test` to download another split. Keep test images sealed until model selection is complete.
