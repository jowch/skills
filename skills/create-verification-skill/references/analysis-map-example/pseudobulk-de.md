# Pseudobulk differential expression

Sums counts per donor and cell type, then tests treated against control donors with DESeq2. Figure 2 and Table 1 come from this analysis.

## Inputs and outputs

- Reads `qc/filtered.h5ad` and `metadata/samples.csv`.
- Writes `de/<cell_type>.csv`, one row per gene, and `figures/fig2_volcano.pdf`.

## How to run it

- One cell type: `python scripts/pseudobulk.py --cell-type monocyte --out scratch/$RUN_ID/de`.
- All cell types: `snakemake de --directory scratch/$RUN_ID`.

## How to check it

- Known answer: `tests/data/sim_counts.h5ad` has 6 simulated donors, 3 per group, and 200 genes. 20 genes have a planted log2 fold change of 1. Run `python tests/check_pseudobulk.py`. It passes when at least 18 of the 20 planted genes have FDR below 0.05, at most 2 other genes do, and the estimated fold changes of the planted genes fall between 0.7 and 1.3.
- No effect: `tests/data/sim_null.h5ad` has the same design with no planted genes. The same script expects at most 2 genes below FDR 0.05.
- Plot: in `figures/fig2_volcano.pdf`, *ISG15* and *IFIT1*, the interferon genes the treatment induces, sit in the upper right. A volcano with no genes past the FDR line, or thousands, means the design or the labels are wrong.
- Gene count: the number of rows in `de/monocyte.csv` matches the number of genes in `qc/filtered.h5ad`.

## Gotchas

- All treated samples were sequenced on one run day. A treatment effect on the real data cannot be told apart from the run day. See the decision log.
- Testing per cell instead of per donor counts each cell as a sample and gives tiny p-values. The design has 6 samples, not thousands.
- `samples.csv` uses donor IDs like `D01`. The count matrix uses `donor_1`. `scripts/ids.py` maps them.
