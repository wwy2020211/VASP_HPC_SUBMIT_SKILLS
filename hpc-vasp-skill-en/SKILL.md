---
name: hpc-vasp-slurm-workflow
description: Inspect Slurm resources and minimize queue-to-result time for VASP SCF, relaxation, fixed-density BAND and Wannier90 workflows; choose CPU/GPU, validate compatibility, submit independent shards and dependencies, recover safely. Use for new clusters, P100/V100/V100S/A100/H200, queue analysis, memory failures and band merging. Never change unrelated jobs.
---
# HPC / VASP / Wannier90 Resource Scheduling Skill

Objective: minimize **total time from submission to usable scientific results**, not just execution time or GPU count. Preserve the physical model and avoid unnecessary waiting, recomputation and resource consumption. Designed for Slurm clusters; rewrite the scheduler adapter before using other schedulers.

## Operating rules
1. Establish the project root, scientific objective, accuracy requirements, completed files and scope of user authorization. Begin with read-only checks; never automatically cancel, modify or submit jobs. Never cancel all jobs by username. Leave unrelated projects (H200 relaxations in the historical case) untouched.
2. Collect resources, queues, priorities, permissions and history with `scripts/probe.sh [partition] [node]`; see `references/operations.md`. Do not transplant Berlin partition names, paths or GRES names to another cluster.
3. Classify the workload: GPU or CPU for SCF/RELAX; independent k-point shards for fixed-density DFT BAND; preferably a validated CPU build for the Wannier interface; one CPU per independent spin for serial Wannier90; small CPU jobs for merging and analysis. Verify independence and build support for HSE, SOC, DFPT and special functionality first.
4. Select resources according to genuinely schedulable CPUs, host RAM, GRES, account and QOS. Consider idle CPUs on GPU nodes where CPU-only jobs are permitted. Do not request unused GPUs or confuse host RAM with VRAM. Run a short real pilot to establish binary/MPI/GPU architecture compatibility, peak memory, runtime and numerical accuracy; `--test-only` is not a scheduling promise.
5. Before submission, freeze POSCAR/POTCAR/INCAR/KPOINTS, software versions and source CHGCAR/WAVECAR; record paths, hashes, parameters and job IDs. Verify working directories, dependencies, storage and quotas. Complete preflight before submitting with explicit configuration. See `scripts/run-stage.sh` for CPU/GPU/serial Wannier templates.
6. For ordinary collinear semilocal DFT(+U) fixed-potential BAND following converged SCF, use `scripts/band.py prepare`, `scripts/run-band-array.sh` and `scripts/band.py merge`. Preserve original k-point order, repeated endpoints and both spins. Do not shard SCF or concatenate MMN matrices. See the operations manual for a complete example.
7. Prefer DAGs `SCF → BAND array → MERGE` and `SCF → INTERFACE → DP/EG(spin1,spin2)`. Serialize only genuine data dependencies. Use afterok, and require scripts to validate scientific success before returning zero. Choose concurrency according to quotas, memory, I/O and queue time, not an unconditional `%1` or unlimited concurrency.
8. Diagnose job steps, logs and inputs first. Distinguish CPU OOM, GPU OOM, ABI/cc70 errors, electronic nonconvergence, incorrect working directories and invalid dependencies. Recompute only failed stages or shards; never overwrite validated output.
9. Acceptance requires Slurm COMPLETED 0:0, normal program termination, physical convergence or required dimension/output checks, and consistent provenance. DIS10 screening, reaching iteration limits and occupations from non-self-consistent shards are not evidence of final convergence.
10. Deliver a resource plan (candidate partitions, GPU models, CPU/RAM/VRAM, estimated queue and run times with evidence), commands, job manifest, acceptance results, uncertainties and recovery plan. If only pasted logs are available, explicitly state that live cluster login and verification are unavailable.

## Minimum information for a new cluster
`hostname; sinfo; scontrol show partition; scontrol show node; squeue; sshare; sacctmgr show assoc`; GPU models and VRAM, CUDA/NVHPC/MPI, CPU/GPU VASP paths and Wannier90 version; account/QOS, CPU-only eligibility on GPU partitions, working directory and quota. Copy `scripts/cluster.env.example` to a site-specific file and populate it; do not run the example unchanged.

## Package navigation
- `references/operations.md`: complete operations manual, resource selection, commands, troubleshooting and measured results.
- `references/berlin-case.md`: historical evidence, successful strategies and site-specific configuration that must not be blindly transferred.
- `scripts/probe.sh`: read-only resource snapshot.
- `scripts/run-stage.sh`: explicit environment and working-directory launcher for CPU, GPU and Wannier stages (pilot required).
- `scripts/band.py`: independent k-point sharding, strict parsing, repeated-point and target-window acceptance; collinear ISPIN=2 only.
- `scripts/run-band-array.sh`: one GPU per array task, executing one or more shards sequentially; no success marker on failure.
- `scripts/cluster.env.example`: example site configuration.

## Non-negotiable boundaries
Never reduce ENCUT, NBANDS, k-point density or convergence standards, or change U, magnetism or pseudopotentials without authorization to reduce queue time. Check actual NBANDS and results when performance parameters change. Do not circumvent account, QOS, GRES, cgroup or sharing policies. Do not use GPUs or compute nodes without a valid allocation. Login nodes are for lightweight inspection and preparation; large-file validation, merging and matrix processing belong inside appropriate jobs.

## Local validation limits
`python3 scripts/test-band.py` runs synthetic tests without a cluster: 180 → 12 × 15 splitting, rejection of all-band threshold violations, target-band acceptance, rejection of target-band errors, truncation and changed CHGCAR. Shell templates were checked with `bash -n`. No live cluster login or VASP execution was performed; every real deployment requires a pilot. This package is not an automatically installed ChatGPT plugin; use it as a reference Skill in future conversations or port it to an execution environment supporting SKILL.md.
