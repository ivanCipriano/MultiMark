# Report di P8: lunghezza del messaggio dei post-hoc (ADR-020)

`P8 report (ADR-020), 2026-12-15T12:49:25+01:00, store <WMB>/artifacts; bootstrap 1000`

Rigenerato dai soli artefatti con `python scripts/report_p8.py --out <cartella>` (sola lettura dello store). Log: `docs/milestone_logs/P8_report.txt`.

## Note

- A m = 24 con i nomi i risultati sono quelli di P6 (`multimark` e52b040770df e 3fed1f1c1e24): identità di codice marcato, stati, rilevazioni e decisioni verificata in fase 1 (`P8_phase1_check_m24.txt`).
- Sotto T1.4, T1.5, T2.1 e T2.5 la casualità dell'attacco dipende da metodo e configurazione (`sample_rng` con il `sample_id` del marcato): lunghezze diverse ricevono estrazioni diverse sullo stesso programma.
- `bit_accuracy` conta 0 bit corretti per le rilevazioni fallite (e gli inserimenti falliti).
- La libreria è stata modificata dopo il congelamento di P6 solo per P8 (`parity_bits`, `maxdist`; copia `build/patched/multimark_p8` = b2b6c18 + 15 patch); P6 resta su `build/patched/multimark`.
- Livello del caso: `message_accuracy` 2^−m, `bit_accuracy` 0,5.
- ΔTPR = TPR del marcato pulito − TPR dell'attaccato sugli stessi campioni (positivo = perdita, come ΔPass@1); nel log della fase 4 la colonna `dTPR` aveva il segno opposto.
- IC 95%: bootstrap per problema (1.000 ricampionamenti) per TPR, message_accuracy e bit_accuracy, appaiato per ΔTPR; Wilson per le quote OK/PARTIAL/FAILED; Clopper-Pearson per l'FPR sul codice umano; Pass@1 e ΔPass@1 con il bootstrap per problema della pipeline. Nella media dei due modelli gli stessi problemi ricampionati per i due modelli; solo il valore per quote, FPR e Pass@1.
- `nreg_k` solo se 2^m ≥ 16·k (`nreg16` per m ≥ 8, `nreg1024` per m = 16, 20, 24), altrimenti «n/d».
- FPR sul codice umano: uguale nelle tabelle con e senza attacco (i negativi non si attaccano).
- Siti sufficienti: N contato con `multimark` (copia di P8) sul codice di partenza dei positivi; N ≥ B è necessario ma non sufficiente per coprire tutte le posizioni (gli indici di siti diversi possono coincidere).

## Figure

- `fig_a_clean_tpr_msgacc`: TPR all'1% di FPR (sopra) e message_accuracy (sotto) in funzione di m, test senza attacco, media dei due modelli con IC 95% (bootstrap per problema); B arancione, D verde, con i nomi linea continua, senza nomi tratteggiata; a m = 24 con i nomi i valori di P6; stella blu = MCSS di P6, dove disponibile. Livello del caso: message_accuracy = 2^−m, bit_accuracy = 0,5.
- `fig_b_attacks_L1_tpr`: TPR all'1% di FPR, L1: sotto attacco in funzione di m, un pannello per punto d'attacco, media dei due modelli con IC 95% (bootstrap per problema); stessi colori e tratti della figura (a). Livello del caso: message_accuracy = 2^−m, bit_accuracy = 0,5.
- `fig_b_attacks_L1_msg_acc`: message_accuracy, L1: sotto attacco in funzione di m, un pannello per punto d'attacco, media dei due modelli con IC 95% (bootstrap per problema); stessi colori e tratti della figura (a). Livello del caso: message_accuracy = 2^−m, bit_accuracy = 0,5.
- `fig_b_attacks_L2_tpr`: TPR all'1% di FPR, L2: sotto attacco in funzione di m, un pannello per punto d'attacco, media dei due modelli con IC 95% (bootstrap per problema); stessi colori e tratti della figura (a). Livello del caso: message_accuracy = 2^−m, bit_accuracy = 0,5.
- `fig_b_attacks_L2_msg_acc`: message_accuracy, L2: sotto attacco in funzione di m, un pannello per punto d'attacco, media dei due modelli con IC 95% (bootstrap per problema); stessi colori e tratti della figura (a). Livello del caso: message_accuracy = 2^−m, bit_accuracy = 0,5.
- `fig_b_attacks_L3_tpr`: TPR all'1% di FPR, L3: sotto attacco in funzione di m, un pannello per punto d'attacco, media dei due modelli con IC 95% (bootstrap per problema); stessi colori e tratti della figura (a). Livello del caso: message_accuracy = 2^−m, bit_accuracy = 0,5.
- `fig_b_attacks_L3_msg_acc`: message_accuracy, L3: sotto attacco in funzione di m, un pannello per punto d'attacco, media dei due modelli con IC 95% (bootstrap per problema); stessi colori e tratti della figura (a). Livello del caso: message_accuracy = 2^−m, bit_accuracy = 0,5.
- `fig_c_sufficient_sites`: Frazione di programmi (sopra) e di funzioni (sotto) in cui i siti bastano a riempire le B = m + p posizioni (N ≥ B), in funzione di m, per livello, sul codice di partenza dei positivi di test; tratteggio = solo siti strutturali (configurazioni senza nomi), linea continua = siti strutturali più posizioni dei nomi (configurazioni con i nomi); media dei due modelli con IC 95% (bootstrap per problema). Livello del caso: message_accuracy = 2^−m, bit_accuracy = 0,5.
- `fig_d_embed_status`: Esito dell'inserimento (OK, PARTIAL, FAILED) dei positivi di test in funzione di m, per configurazione e livello, media dei due modelli; a m = 24 con i nomi i valori di P6. Livello del caso: message_accuracy = 2^−m, bit_accuracy = 0,5.

## File

- `tables/p8_rows_long.csv`
- `tables/clean.csv`
- `tables/clean_L1_mean.tex`
- `tables/clean_L1_models.tex`
- `tables/clean_L2_mean.tex`
- `tables/clean_L2_models.tex`
- `tables/clean_L3_mean.tex`
- `tables/clean_L3_models.tex`
- `tables/attack_T1_4_natural_r_1_0.csv`
- `tables/attack_T1_4_natural_r_1_0_L1_mean.tex`
- `tables/attack_T1_4_natural_r_1_0_L1_models.tex`
- `tables/attack_T1_4_natural_r_1_0_L2_mean.tex`
- `tables/attack_T1_4_natural_r_1_0_L2_models.tex`
- `tables/attack_T1_4_natural_r_1_0_L3_mean.tex`
- `tables/attack_T1_4_natural_r_1_0_L3_models.tex`
- `tables/attack_T1_4_random_r_0_5.csv`
- `tables/attack_T1_4_random_r_0_5_L1_mean.tex`
- `tables/attack_T1_4_random_r_0_5_L1_models.tex`
- `tables/attack_T1_4_random_r_0_5_L2_mean.tex`
- `tables/attack_T1_4_random_r_0_5_L2_models.tex`
- `tables/attack_T1_5_k_5.csv`
- `tables/attack_T1_5_k_5_L1_mean.tex`
- `tables/attack_T1_5_k_5_L1_models.tex`
- `tables/attack_T1_5_k_5_L2_mean.tex`
- `tables/attack_T1_5_k_5_L2_models.tex`
- `tables/attack_T1_6_convert.csv`
- `tables/attack_T1_6_convert_L1_mean.tex`
- `tables/attack_T1_6_convert_L1_models.tex`
- `tables/attack_T1_6_convert_L2_mean.tex`
- `tables/attack_T1_6_convert_L2_models.tex`
- `tables/attack_T1_6_convert_L3_mean.tex`
- `tables/attack_T1_6_convert_L3_models.tex`
- `tables/attack_T2_1_b_all.csv`
- `tables/attack_T2_1_b_all_L1_mean.tex`
- `tables/attack_T2_1_b_all_L1_models.tex`
- `tables/attack_T2_1_b_all_L2_mean.tex`
- `tables/attack_T2_1_b_all_L2_models.tex`
- `tables/attack_T2_4_p_0_5.csv`
- `tables/attack_T2_4_p_0_5_L1_mean.tex`
- `tables/attack_T2_4_p_0_5_L1_models.tex`
- `tables/attack_T2_4_p_0_5_L2_mean.tex`
- `tables/attack_T2_4_p_0_5_L2_models.tex`
- `tables/attack_T2_5_n_2_around.csv`
- `tables/attack_T2_5_n_2_around_L1_mean.tex`
- `tables/attack_T2_5_n_2_around_L1_models.tex`
- `tables/attack_T2_5_n_2_around_L2_mean.tex`
- `tables/attack_T2_5_n_2_around_L2_models.tex`
- `tables/attack_T2_5_n_2_around_L3_mean.tex`
- `tables/attack_T2_5_n_2_around_L3_models.tex`
- `tables/attack_T4_1_rename_true.csv`
- `tables/attack_T4_1_rename_true_L1_mean.tex`
- `tables/attack_T4_1_rename_true_L1_models.tex`
- `tables/attack_T4_1_rename_true_L2_mean.tex`
- `tables/attack_T4_1_rename_true_L2_models.tex`
- `sites/sufficient_sites.csv`
- `sites/sufficient_sites.tex`
- `checks/pass1_L3_changes.csv`
- `checks/fpr_human_above_1pct.csv`
- `figures/fig_a_clean_tpr_msgacc.pdf`
- `figures/fig_a_clean_tpr_msgacc.png`
- `figures/fig_b_attacks_L1_msg_acc.pdf`
- `figures/fig_b_attacks_L1_msg_acc.png`
- `figures/fig_b_attacks_L1_tpr.pdf`
- `figures/fig_b_attacks_L1_tpr.png`
- `figures/fig_b_attacks_L2_msg_acc.pdf`
- `figures/fig_b_attacks_L2_msg_acc.png`
- `figures/fig_b_attacks_L2_tpr.pdf`
- `figures/fig_b_attacks_L2_tpr.png`
- `figures/fig_b_attacks_L3_msg_acc.pdf`
- `figures/fig_b_attacks_L3_msg_acc.png`
- `figures/fig_b_attacks_L3_tpr.pdf`
- `figures/fig_b_attacks_L3_tpr.png`
- `figures/fig_c_sufficient_sites.pdf`
- `figures/fig_c_sufficient_sites.png`
- `figures/fig_d_embed_status.pdf`
- `figures/fig_d_embed_status.png`
