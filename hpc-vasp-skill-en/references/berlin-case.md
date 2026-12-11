# TU Berlin measured case study (10–11 December 2026)

The following comes from historical scripts and terminal records supplied by the user during this workflow. It is not a live resource inventory or configuration for another cluster. Revalidate availability, permissions, accounting, versions and performance.

## Resource snapshot
- P100: GRES `gpu:tesla`, feature `tesla_p100`. Nodes gpu001/002/003 were historically idle, with 40 CPUs and 515000 MiB configured RAM each; gpu021 had 40 CPUs and 257000 MiB; other mixed nodes included gpu005. Historical partition time limits: gpu_short 24h, gpu 7d, standard 14d. CPU-only jobs succeeded. Idle CPUs on GPU nodes could be used without requesting a P100 GPU, subject to site rules.
- V100S: GRES `gpu:v100s`, feature `tesla_v100s`, 16 CPUs/node, 385540 MiB RAM, historical GPU capacity 32GB. gpu048–052 had one GPU each; gpu053/054/058/059/060 had two each, 15 GPUs in total. Some belonged to scioi_gpu and others to ex_scioi_gpu. Partition AllowAccounts and observed execution appeared inconsistent; the user's actual pilot/jobs succeeded at the time, but this does not establish access for other accounts or at present. Respect administrator authorization.
- Earlier tests excluded gpu022,023,024,026,027 to avoid competing with unrelated GPU projects; this is not a universal rule. Pending H200 jobs belonged to a separate project and were left untouched.
- `--test-only` once predicted a wait of about 72 hours, whereas actual jobs started quickly. Treat it as guidance only. Historical fair-share/age/job-size weights are site-specific.

## Local binaries (historical paths; verify on the same cluster)
CPU VASP+Wannier: `/beegfs/scratch/weiya/software/2026_07_Source_Code/vasp.6.6.1_w90/bin/vasp_std`, OpenMPI 5.0.10, UCX 1.20.0 and user-installed FFTW. Wannier90: `/beegfs/scratch/weiya/software/wannier90-3.1.0/wannier90.x`, then a serial build. Ordinary GPU cc70: `/beegfs/scratch/weiya/vasp_gpu_cc70/bin/vasp_std_gpu`, with `env_vasp_gpu.sh` in the same directory tree (verify exact location). An older GPU+W90 build lacked a cc70 device symbol, causing V100S A2 interface job 2190878 to fail after about 11s. This did not mean the ordinary cc70 GPU build could not run BAND. The successful GPU wrapper used `mpirun --bind-to none -np "$NR" "$VASP"`, OMP=1 and NCORE=1; this reflects local ABI/binding experience.

## Measured results
| Calculation | Configuration / outcome | Measurement |
|---|---|---|
| Original EDP BAND | 180 k-points, 384 bands, 2 P100s, KPAR2, GPU OOM | Failed after ~2m17–21s; host MaxRSS ~105–106GiB; GPU OOM is not host RAM exhaustion |
| EDP on V100S | 12 × 15, 6 array elements each running two shards, 1 V100S, 1 MPI rank, 4 requested CPUs, 200G requested RAM per task | ~15–16min per element; all three systems completed |
| P21N80/81 BAND | Same 12 × 15 V100S strategy | ~17–33min per element; 12/12 array elements successful; merge 1–2s |
| EDP merge | Initial all-384-band 0.05eV tolerance failed | Repeated-point differences ~0–1 µeV for bands 113–336; ≤~4 µeV within EF ±5eV; maximum across all repeated pairs and bands ~0.245eV (P); retained and warned, no claim of high-band convergence |
| Original MASTER/A2 interface | CPU OOM; split SCF and interface | MASTER SCF 2h13m, interface 4h40m; A2 SCF 7h21m, interface 7h40m |
| A/B DIS10 | 9 models, 18 single-core tasks, reused MASTER interface | ~7–17min/task; normal exit is not disentanglement convergence |
| Final A2 DP224 | 128 k-points, two spins, 1 CPU and 12G per task | 10m03s/10m07s; W90 main stage ~7.8s, output/plot ~500s; per spin hr539M, tb1.7G, wsvec518M, chk687M, u190M |
| P21N80/81 SCF | 16 k-points, 384 bands, PBE+U2 | 10h24m/10h56m; do not reuse the earlier 1–2h estimate |
| P21N DP/EG | 224/32 orbitals, both spins | All 8 W90 jobs reported All done; DP hr84M each, EG hr1.8M each |
| SNO161 | NELECT1249, 768 bands, SCF 19 actual irreducible k-points; BAND 16+16+16+16+8 | SCF 2h15m44s; first 4 shards ~30min each, last 15m32s; all successful, no W90 outputs found |

The cause of EDP's highest-empty-band error was not conclusively established. Incomplete high-unoccupied-band convergence is a plausible hypothesis requiring independent tests with more NBANDS or changed convergence settings. Acceptance did not simply relax the all-band threshold: it specified the scientific target, retained every discrepancy and stated the validated scope. Validate P21N low-energy results independently; do not transfer the EDP numerical error bounds to P21N.

## Key recovery lessons
1. The original combined CPU SCF/interface ran out of memory. Separate SCF and the dedicated interface on nodes with adequate RAM, preserving converged SCF data. Size interface requests using matrix dimensions and historical peak memory, not arbitrary reductions.
2. BAND shards shared the same converged CHGCAR, used explicit k-points and retained path endpoints. Remove unnecessary `%1` throttling. When replacing the original BAND, hold the P21N interface first and safely rebind its dependencies; leave unrelated jobs unchanged.
3. A2 PREP 2192939 failed because its cwd was the wannier_test root, not because VASP failed. The interface had already generated both spins' AMN/MMN/EIG. Create a separate w90_final directory, symlink large inputs, copy `.win`, complete four blocks using POSCAR/KPOINTS/IBZKPT with complete_win.py, check AMN 224×128×224 and MMN 224×128×6, set num_iter0. Two new single-core jobs 2193580/2193581 succeeded.
4. A1 maximal localization took ~282s/iteration, over 16h for about 206 steps. A6 was not run. Maximal localization is distinct from disentanglement; do not blindly run longer just for smaller spread. At fixed A5 subspace the theoretical maximum reduction in gauge-dependent spread is about 1.18% of the total (spin1); further disentanglement in A6 could also change ΩI. This scientific judgment is not a universal resource scheduling rule.

## Original evidence (conversation uploads, not distributed with this Skill)
- `Pasted markdown(20261211-011630).md`: P100 sinfo and test-only; `Pasted markdown(20261211-051804).md`: partitions, fair-share and scheduler configuration.
- `Pasted markdown(6).md`, `Pasted markdown(7).md`: V100S nodes and GRES; `Pasted markdown(8).md`: cc70 device-symbol failure.
- `Pasted markdown(20261211-045254).md`: GPU OOM; `Pasted markdown(20261211-053610).md`: actual GPU wrapper.
- `submit_EDP_P21N_V100S.sh`: original 12 × 15 sharding, arrays, merging and dependency-rewiring script (strict all-band tolerance and `%1` were subsequently corrected on the cluster; the original is not the final template). `submit_P21N_PBEU2.sh`: original SCF/BAND/interface/DP/EG workflow.
- `Pasted markdown(20261210-202604).md`: original W90 job script and complete_win; `Pasted markdown(20261211-164812).md`: A/B/C W90 results; `Pasted markdown(20261211-165559).md`: final A2 success and 161-atom SCF/BAND acceptance.
- Some EDP/P21N job accounting, merge patches and throttle changes came directly from pasted terminal output in the conversation, not from assumptions that the original uploaded scripts had been corrected.
