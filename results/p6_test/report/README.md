# Report (M14)

Rigenerato dai soli artefatti con `python scripts/report.py`.

> Copia per la pubblicazione: sono state tolte le righe e le curve di SWEET e PromptMark e le figure
> riassuntive che li contenevano; i nomi dei file non hanno più il punto (`T1.6` → `T1_6`).

## File

- `tables/metrics_long.csv`
- `tables/main_L1`
- `tables/main_L2`
- `tables/main_L3`
- `tables/main_L3_by_dataset`
- `tables/imperceptibility_L1`
- `tables/attacks_L1`
- `tables/attacks_L2`
- `tables/attacks_L3`
- `figures/tpr_vs_intensity_T1_6`
- `figures/tpr_vs_intensity_T2_5`
- `figures/roc_acw_qwen25_coder_7b_L1_python`
- `figures/roc_acw_qwen25_coder_7b_L2_python`
- `figures/roc_acw_qwen25_coder_7b_L3_python`
- `figures/roc_acw_deepseek_coder_6p7b_L1_python`
- `figures/roc_acw_deepseek_coder_6p7b_L2_python`
- `figures/roc_acw_deepseek_coder_6p7b_L3_python`
- `figures/roc_stone_qwen25_coder_7b_L1_python`
- `figures/roc_stone_qwen25_coder_7b_L2_python`
- `figures/roc_stone_qwen25_coder_7b_L3_python`
- `figures/roc_stone_qwen25_coder_7b_L1_java`
- `figures/roc_stone_qwen25_coder_7b_L2_java`
- `figures/roc_stone_qwen25_coder_7b_L3_java`
- `figures/roc_stone_qwen25_coder_7b_L1_cpp`
- `figures/roc_stone_qwen25_coder_7b_L2_cpp`
- `figures/roc_stone_qwen25_coder_7b_L3_cpp`
- `figures/roc_stone_deepseek_coder_6p7b_L1_python`
- `figures/roc_stone_deepseek_coder_6p7b_L2_python`
- `figures/roc_stone_deepseek_coder_6p7b_L3_python`
- `figures/roc_stone_deepseek_coder_6p7b_L1_java`
- `figures/roc_stone_deepseek_coder_6p7b_L2_java`
- `figures/roc_stone_deepseek_coder_6p7b_L3_java`
- `figures/roc_stone_deepseek_coder_6p7b_L1_cpp`
- `figures/roc_stone_deepseek_coder_6p7b_L2_cpp`
- `figures/roc_stone_deepseek_coder_6p7b_L3_cpp`
- `figures/roc_mcgmark_qwen25_coder_7b_L1_python`
- `figures/roc_mcgmark_qwen25_coder_7b_L2_python`
- `figures/roc_mcgmark_qwen25_coder_7b_L3_python`
- `figures/roc_mcgmark_deepseek_coder_6p7b_L1_python`
- `figures/roc_mcgmark_deepseek_coder_6p7b_L2_python`
- `figures/roc_mcgmark_deepseek_coder_6p7b_L3_python`
- `figures/roc_mcss_main_qwen25_coder_7b_L1_python`
- `figures/roc_mcss_main_qwen25_coder_7b_L2_python`
- `figures/roc_mcss_main_qwen25_coder_7b_L3_python`
- `figures/roc_mcss_main_deepseek_coder_6p7b_L1_python`
- `figures/roc_mcss_main_deepseek_coder_6p7b_L2_python`
- `figures/roc_mcss_main_deepseek_coder_6p7b_L3_python`
- `figures/roc_multimark_prudent_qwen25_coder_7b_L1_python`
- `figures/roc_multimark_prudent_qwen25_coder_7b_L2_python`
- `figures/roc_multimark_prudent_qwen25_coder_7b_L3_python`
- `figures/roc_multimark_high_capacity_qwen25_coder_7b_L1_python`
- `figures/roc_multimark_high_capacity_qwen25_coder_7b_L2_python`
- `figures/roc_multimark_high_capacity_qwen25_coder_7b_L3_python`
- `figures/roc_multimark_prudent_deepseek_coder_6p7b_L1_python`
- `figures/roc_multimark_prudent_deepseek_coder_6p7b_L2_python`
- `figures/roc_multimark_prudent_deepseek_coder_6p7b_L3_python`
- `figures/roc_multimark_high_capacity_deepseek_coder_6p7b_L1_python`
- `figures/roc_multimark_high_capacity_deepseek_coder_6p7b_L2_python`
- `figures/roc_multimark_high_capacity_deepseek_coder_6p7b_L3_python`
- `tables/efficiency`

## Esclusioni I6 (contaminazione)

- L3, CodeSearchNet e The Stack C++: niente conclusioni sulla correttezza funzionale (nessun Pass@1); si riportano rilevabilità e validità del codice (tree-sitter, py_compile/node --check; javac e g++ solo informazione).

- righe di metriche con `contamination_risk`: 60

## Deviazioni annotate

- **D6**: ACW solo su Python (altri linguaggi NOT_APPLICABLE)
- **D9**: accoppiamento baseline/marcato approssimato (ΔPass@1)
- **D16**: punteggio principale di STONE z_nonsyntax
- **D17**: MCGMark solo su Python (altri linguaggi NOT_APPLICABLE)
- **D20**: riferimento di fpr_llm e ΔPass@1: baseline gemella
- **D32**: outlier del paper (patch 0004), selezione rifatta
- **D35**: regole Ruff equivalenti alle regole Sourcery di ACW
- **D36**: opzioni di esbuild oltre --bundle
- **D37**: accoppiamento uguale per tutti i metodi (CodeBLEU, ΔNLL)
- **D23**: ciclo di correttezza sui soli esempi del prompt
- **D27**: ciclo di correttezza spento
- **D31**: estensione locale della griglia oltre δ = 4
- **D33**: prompt di attacco v2 approvati
- **D34**: controllo negativo sulla baseline riscritta
- **D42**: limite di tempo di Sourcery: campioni oltre il limite FAILED
- **D38**: misure al netto della formattazione (impercettibilità)
- **D39**: negativi di CodeSearchNet senza le funzioni già usate in L1
- **D40**: ClassEval con 2.048 token nuovi
- **D41**: ClassEval 17, 48, 58 fuori da Pass@1 (91 classi)

## Efficienza

- MCGMark: tempi con la patch 0003 (solo prestazioni); speed-up della 0003 sull'oracle 3,11x (568,8 s -> 182,7 s su 9 generazioni, A100 80 GB; audit di MCGMark, Tempi).
- GPU n/d: i manifest delle fasi girate prima della M13 non la registravano.
- Una riga per campione: i tentativi ripetuti dopo una ripresa non si contano due volte.

## Metodi post-hoc (P6)

- `mcss` e `multimark`: una riga per configurazione congelata, colonna `label` (`main`, `prudent`, `high_capacity`; vuota per gli altri metodi), soglie L1+L2 di sviluppo congelate (ADR-019).
- L3 = solo ClassEval per i positivi; l'FPR di L3 sui negativi umani Python di L3 (anche CodeSearchNet), quello di ClassEval in `fpr_human|classeval`.
