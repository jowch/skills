# Verification map for the treatment study

Read this index before running anything, then use the matching analysis file.

## Baseline

- Create the environment with `conda env create -f environment.yml` and activate `treatment-study`.
- Raw counts are at `/data/treatment-study/raw/`, read-only. `scripts/check_data.sh` confirms the checksums.
- Write all outputs under `scratch/$RUN_ID/`. Never write into `data/` or `results/`.
- `scripts/check_all.sh` runs every known-answer check in about two minutes.

## Analyses

- [Pseudobulk differential expression](./pseudobulk-de.md) compares treated and control samples per donor.
