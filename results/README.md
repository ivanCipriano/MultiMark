# Results

Results of the thesis experiments on MultiMark and MCSS, produced with the benchmark `wm-bench`.
They were added after the tag `thesis-release`, which contains only the code.

| Folder | Content |
|---|---|
| `p6_test/report/` | main test results: detection, attacks, imperceptibility, efficiency |
| `p6_test/aggregated/` | detection aggregated over k functions of the same user |
| `p6_test/thesis_figures/` | figures of the thesis and the script that draws them |
| `p6_test/registry_size/` | TPR against the number K of identifiers in the registry |
| `p7c_flip_rate/by_channel/` | flip rate of each channel under each attack |
| `p7c_flip_rate/t2_1_by_type/` | attack T2.1 split by type of transformation |
| `p8_message_length/` | message length m = 4, 8, ..., 24 bits: clean test, attacks, report |

## Conventions

- Levels: L1 = HumanEval+ and MBPP+, L2 = CodeNet, L3 = ClassEval and CodeSearchNet.
- Configurations: `mcss` main, `multimark` prudent (B in the thesis) and high_capacity (D).
- TPR is measured at 1% FPR, with thresholds fixed on the development split.
- Figures and the README files of the reports are in Italian. Codes such as D9 or ADR-020, and the
  logs named in the reports, belong to `wm-bench`.
- The benchmark also covers SWEET and PromptMark. Their rows and curves, and the summary figures that
  showed them, are not included here; all the other rows are unchanged.
- `make_figures.py` also needs the `capacity_v3_*` tables, which are not included here.
- `sha256sum -c SHA256SUMS`, run from this folder, checks the files.
