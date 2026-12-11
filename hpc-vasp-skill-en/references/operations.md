# Slurm HPC operations manual: from resource discovery to usable scientific results

## 0. Priorities: scientific correctness > time to results > resource consumption
For each candidate resource estimate T = queue + compute + I/O + postprocessing + retry risk. For a parallel DAG, use the critical path rather than summing all branches. Compare pilots with identical physical settings. Record queue and execution times instead of comparing GPU models alone. Accounting follows each site's rules; GPU hours and CPU hours are not interchangeable.

## 1. Resource reconnaissance (read-only)
```bash
bash /path/to/skill/scripts/probe.sh
sinfo -N -p gpu,gpu_short -o '%18N %18P %9t %16C %10m %10e %28G %40f'
scontrol show node NODE
squeue -w NODE -o '%.18i %.15P %.10u %.8T %.10M %.4D %R'
scontrol show partition PARTITION
scontrol show job -o JOBID
squeue --start -u "$USER"
sprio -u "$USER"
sshare -u "$USER" -l
sacctmgr show assoc where user="$USER"
scontrol show reservation
```
- `%C` = allocated/idle/other/total CPUs; `%m` = configured host RAM in MiB; `%e` = OS-reported free memory, not Slurm-allocatable memory; `%G` = configured GRES, not remaining GPUs.
- Estimate schedulable resources using `CPUAlloc/CPUEfctv`, `RealMemory/AllocMem`, `CfgTRES/AllocTRES` and GresUsed where available. Reservations, backfill plans, partition restrictions and sharing rules may constrain nodes. Deduplicate by node name: one node listed in several partitions is still one node.
- `idle` does not guarantee availability; `mix` may have spare CPU/GPU resources. Investigate `down/drain/maint/reserved/planned`. An apparently full node does not imply all GPUs are computing, and free VRAM does not imply allocatable GRES. Inspect visible devices only after obtaining a GPU allocation; never borrow another user's devices.
- Check partition restrictions, account associations, QOS, MaxJobs/MaxSubmit/GrpTRES, default GPU/CPU binding and exclusivity policies. Historical success does not imply permanent authorization. `--test-only` provides an estimate, not a guarantee; where permitted, use a short real pilot.
- `Priority`: inspect fair-share, age, job size, QOS; `Resources`: CPU, RAM and GPU must all fit; `Dependency`: inspect upstream jobs; `DependencyNeverSatisfied`: repair or resubmit dependencies; `AssocMax...`/`QOSMax...`: reduce concurrency or contact administrators, never bypass limits.

### Confirm GPU devices (only within an allocated compute node)
```bash
nvidia-smi -L
nvidia-smi --query-gpu=index,name,memory.total,memory.used,utilization.gpu,driver_version --format=csv
nvidia-smi topo -m
printf '%s\n' "${CUDA_VISIBLE_DEVICES:-unset}"
command -v mpirun; mpirun --version
ldd "$GPU_VASP" | grep -Ei 'not found|mpi|cuda|acc|nvhpc'
# If cuobjdump is installed, use it for static inspection only, not as a substitute for a real functional test.
cuobjdump --list-elf "$GPU_VASP" | head -40
```
GPU architectures: P100=cc60; V100/V100S=cc70; A100=cc80; H100/H200=cc90. Verify actual model and memory capacity: P100 commonly 12/16GB, V100 16/32GB, V100S 32GB, A100 40/80GB, H200 141GB. Do not infer free VRAM from model alone. The executable, linked libraries and GPU execution paths must support the relevant architecture. The CUDA version shown by `nvidia-smi` is the maximum supported by the driver, not necessarily the toolkit version used by the program.

## 2. Workload classification and resource combinations
| Workload | Preferred resource | Starting configuration (not universal) | Caution |
|---|---|---|---|
| Large relaxation or SCF | Compatible GPU or CPU | 1 GPU + 1 rank + 1–4 CPUs; CPU pilot with 16–32 ranks | SCF and ionic steps are coupled; do not independently shard k-points |
| Ordinary semilocal fixed-potential BAND | Single-GPU shards | 1 rank/GPU, KPAR=1, NCORE=1, start with 15 k-points/shard | Adjust shard size using measured VRAM |
| One multi-GPU job | Only when benefit is verified | ranks = GPUs; KPAR divides ranks and is ≤NKPTS | Communication, replication, memory, topology and actual NBANDS |
| VASP Wannier interface | CPU W90-enabled build | 16 ranks, KPAR=1, NCORE=1, high-RAM pilot | AMN/MMN generation may cause OOM; do not assume ordinary GPU build supports it |
| DP projection / EG disentanglement / MLWF | CPU W90 | 1 CPU per spin, OMP/BLAS=1, start with 8–12G | Re-estimate for large matrices; benchmark an MPI W90 build separately |
| Merge and validation | Small CPU job | 1–2 CPUs, start with 4–8G | I/O and file size may dominate |
| Bader, PDOS, local Hamiltonian | CPU | Benchmark I/O, RAM and parallelism separately | Do not request a GPU merely because the node has one |

A so-called GPU-only job still needs host CPUs, RAM, MPI and I/O; no VASP job uses literally zero CPU resources. If GPU partitions permit CPU-only jobs, request `--ntasks=... --cpus-per-task=... --mem=...` without `--gres` or `--gpus`; confirm actual AllocTRES contains no GPU. Never occupy GPUs or monopolize nodes against policy. For multiple independent jobs, allow the scheduler to colocate small CPU-only jobs and GPU jobs on the same node if sharing policy and CPU/RAM capacity permit. Do not launch processes outside your allocation.

CPU: for traditional MPI-only execution set `OMP_NUM_THREADS=1`; benchmark NCORE/KPAR using rank divisors, k-point count and memory. Avoid setting NPAR concurrently. More ranks are not automatically faster. GPU: start with one MPI rank per GPU, NCORE=1, KPAR=1 or a compatible divisor; baseline OMP=1 then test 2/4 threads if OpenMP is supported. `--cpus-per-task=4` does not automatically make VASP use four cores. Choose `srun --mpi=pmix` or `mpirun` to match the build; do not blindly nest MPI launchers. Follow site binding policy; the historical `mpirun --bind-to none` workaround is not a universal optimum.

## 3. Preflight and pilots
1. Scientific parameters: POSCAR/POTCAR element order, ZVAL, NELECT, ISPIN/SOC, MAGMOM, U, GGA, ENCUT, k mesh, NBANDS, LMAXMIX, FFT grid, algorithm, EDIFF and output flags. Change only performance parameters in benchmarks. Actual NBANDS may be padded according to ranks; inspect OUTCAR. DFT+U fixed-density BAND requires CHGCAR written using appropriate LMAXMIX during SCF (d=4, f=6, depending on pseudopotentials).
2. Binaries: distinguish CPU/GPU and interface builds; verify VASP version, compilation options, CUDA/NVHPC, MPI ABI, shared libraries and GPU cc architecture. Avoid modules overwriting a correct environment. Test real computation: successful `vasp --version` does not establish GPU kernel/interface compatibility.
3. Provenance: converged SCF CHGCAR/WAVECAR must belong to the same structure, pseudopotentials and settings. WAVECAR also requires compatible k-points, spin, NBANDS, basis and binary. Do not reuse incompatible WAVECAR on a different k-path. Use new directories and absolute paths; freeze completed sources. Symlinks are suitable for read-only large matrices, not in-place writes to source CHGCAR/WAVECAR.
4. Resources: check host RAM and VRAM separately; storage/inodes with `df -h .; df -i .` and site quota commands. For CPU OOM inspect actual cgroup/step and per-rank usage. MMN scales approximately as `NK × Nneighbor × NB^2`, AMN as `NK × NB × NW`, hr as `NR × NW^2`. Text file size is not peak RAM. W90 tb/u/wsvec output may take longer than the computation itself.
5. Pilot: short execution, separate directory, same scale or representative subtask. Record submission/start/end, EDIFF, peak VRAM, RAM, NBANDS, CPU/GPU utilization and output completeness. For fixed-potential BAND first test 1–3 k-points for correctness, then 15 for VRAM/time. A smaller SCF k-mesh pilot measures performance/compatibility only and cannot replace production SCF. Never let a nonconverged short pilot automatically trigger production.
6. `--test-only` examples (no submission):
```bash
sbatch --test-only -p "$CPU_PARTITIONS" -N1 -n1 -c1 --mem=12G -t 00:30:00 --wrap='hostname'
sbatch --test-only -p "$GPU_PARTITIONS" --gres="$GPU_GRES" -N1 -n1 -c4 --mem=100G -t 00:30:00 --wrap='hostname'
```
For a real minimal GPU probe, if authorized, use the same resource flags with `sbatch --wrap='hostname; nvidia-smi -L; nvidia-smi'` and short walltime; record its job ID. This only establishes that resources/environment can start, not that VASP works. Use the stage/BAND templates below for a real VASP pilot.

## 4. General stage submission template
Copy `cluster.env.example` to a local `cluster.env` and fill actual environment, executable paths and partitions. Replace all example paths with actual project paths. Prepare separate new stage directories with input files, and specify resources explicitly. Never blindly inherit old A100/H200 SBATCH defaults.
```bash
SKILL=/absolute/path/hpc-vasp-skill
CFG=/absolute/path/cluster.env
source "$CFG"
D=/absolute/path/new_scf
export STAGE_DIR="$D"
sbatch --parsable -p "$CPU_PARTITIONS" -N1 -n16 -c1 --mem=200G -t 08:00:00 \
  --chdir="$D" -o "$D/slurm-%j.out" -e "$D/slurm-%j.err" \
  "$SKILL/scripts/run-stage.sh" "$CFG" cpu-scf
# Or GPU SCF (do not submit both variants simultaneously in the same directory).
sbatch --parsable -p "$GPU_PARTITIONS" --gres="$GPU_GRES" -N1 -n1 -c4 --mem=100G -t 04:00:00 \
  --chdir="$D" -o "$D/slurm-%j.out" -e "$D/slurm-%j.err" \
  "$SKILL/scripts/run-stage.sh" "$CFG" gpu-scf
# The memory/time values above are starting examples; replace using pilot measurements and node specifications.
# W90: independent output per spin; parallel execution in the same directory is possible if inputs are frozen and output names do not collide.
W=/absolute/path/new_wannier
for spin in 1 2; do
  STAGE_DIR="$W" sbatch --parsable -p "$CPU_PARTITIONS" -N1 -n1 -c1 --mem=12G -t 02:00:00 \
    --job-name="w90_s$spin" --chdir="$W" -o "$W/w90-%j.out" -e "$W/w90-%j.err" \
    "$SKILL/scripts/run-stage.sh" "$CFG" w90 "$spin"
done
```
The template does not edit INCAR, resume or cancel jobs automatically. SCF must explicitly enable LWAVE/LCHARG to meet the template's acceptance criteria. RELAX requires force/energy convergence markers. The interface commonly uses validated SCF WAVECAR, preserving k-point order and NBANDS. A specific case used ISTART=1, ICHARG=0, ALGO=None, NELM=1, LDIAG=.FALSE. and LWANNIER90/LWRITE_MMN_AMN; confirm applicability for the version/system rather than copying universally. A fixed-wavefunction interface may not emit the EDIFF marker; ordinary SCF convergence criteria are inappropriate for this stage. The template creates only interface.generated; perform complete matrix validation below before releasing W90 jobs.

### Wannier interface acceptance
```bash
for s in 1 2; do
  head -2 wannier90.$s.amn
  head -2 wannier90.$s.mmn
  awk 'END{print NR}' wannier90.$s.eig
done
```
AMN header = effective NB, NK, NW; MMN header = effective NB, NK, neighbor count; EIG rows = effective NB × NK per spin. Full parsing should validate index coverage, finite values, MMN blocks and neighbor mappings, AMN row count NB×NK×NW, EIG agreement with corresponding SCF states and actual k-point order (never substitute a fabricated grid order for IBZKPT). Verify `.win` unit_cell_cart/atoms_frac/mp_grid/kpoints against interface data. Equal-dimension DP projection with num_iter=0 requires no disentanglement. EG requires frozen-state counts ≤NW and outer-window state counts ≥NW at every k-point. Normal program exit does not establish iterative convergence. A/B DIS10 is screening only.

## 5. Fixed-density BAND parallelism: reproducible 12 × 15 workflow
Applies to ordinary collinear semilocal DFT(+U), with completed SCF and fixed CHGCAR. Do not use for general HSE, algorithms requiring a complete k mesh, SOC/noncollinear calculations (unsupported by this script), or concatenating Wannier MMN. Each shard solves only fixed-potential eigenvalues and can be recomputed independently. Preserve original line-path order and repeated endpoints: no sorting, removal or averaging.

### Preparation
The base directory contains POSCAR/POTCAR/INCAR/KPOINTS; the SCF directory contains POSCAR/POTCAR/INCAR/OUTCAR/CHGCAR. BAND INCAR explicitly sets `ICHARG=11, ISTART=0, ISPIN=2, ISYM=-1, NSW=0, NCORE=1, KPAR=1, LWAVE=.FALSE., LCHARG=.FALSE., NBANDS, NELECT`; disable W90 interface, HSE and other flags that could write source files. Match scientific parameters with SCF. The template conservatively requires textual equivalence for selected tags (explicit vs default settings may be rejected; verify manually instead of deleting checks). The sharding script accepts reciprocal line-mode or explicit reciprocal k-point sequences.
```bash
SKILL=/absolute/path/hpc-vasp-skill
export SKILL_SCRIPTS="$SKILL/scripts"
CFG=/absolute/path/cluster.env
source "$CFG"
BASE=/absolute/path/band_input
SCF=/absolute/path/converged_scf
PARTS=/absolute/path/new_band_parts
OUT=/absolute/path/new_band_merged
# Perform large-file SHA256 checks/postprocessing on appropriate compute nodes; run these commands only in an authorized execution environment.
python3 "$SKILL_SCRIPTS/band.py" prepare "$BASE" "$SCF" "$PARTS" --size 15
```
180 k-points → 12 shards of 15 points. Six array tasks each obtain one GPU and execute two shards sequentially (2×15, not one 30-point VASP run). Six GPUs can run simultaneously; alternatively use 12 one-shard tasks or throttle according to quota. Reduce shard size if OOM; benchmark larger shards if startup overhead dominates. Preserve repeated k-points between adjacent shards (if the original path lacks repeats, design a separate overlap pilot).

### Submission (SCF already completed)
```bash
group=2
nparts=$(wc -l < "$PARTS/parts.txt")
ntasks=$(( (nparts+group-1)/group ))
# Set walltime/RAM after a successful pilot; these are historical requests, not universal optimal values.
a=$(sbatch --parsable --job-name=band_gpu -p "$GPU_PARTITIONS" --gres="$GPU_GRES" \
    -N1 -n1 -c4 --mem=200G -t 06:00:00 --array="1-$ntasks" \
    --chdir="$PARTS" -o "$PARTS/gpu-%A_%a.out" -e "$PARTS/gpu-%A_%a.err" \
    "$SKILL_SCRIPTS/run-band-array.sh" "$CFG" "$PARTS" "$group")
a=${a%%;*}; [[ $a =~ ^[0-9]+$ ]] || exit 1
printf 'array\t%s\n' "$a" >> "$PARTS/jobs.tsv"
# Shell-quote the merge command safely; --bands uses 1-based VASP band indices.
# 113–336 applies only to the historical DP224 case; change to actual target bands for other systems.
printf -v cmd '%q ' python3 "$SKILL_SCRIPTS/band.py" merge "$PARTS" "$OUT" --bands 113 336 --window 5 --tol 0.05
m=$(sbatch --parsable -p "$CPU_PARTITIONS" -N1 -n1 -c1 --mem=4G -t 00:30:00 \
    --job-name=band_merge --dependency="afterok:$a" --kill-on-invalid-dep=yes \
    --chdir="$PARTS" -o "$PARTS/merge-%j.out" -e "$PARTS/merge-%j.err" --wrap="$cmd")
printf 'merge\t%s\n' "$m" >> "$PARTS/jobs.tsv"
```
If SCF is unfinished, prepare must wait for successful SCF; never hash CHGCAR while it is being written. Prepare may be an afterok SCF small job, followed by user-approved array submission. Automated DAGs must dynamically read validated manifests, not calculate shard count using nonexistent files. Slurm `afterok:<array_id>` waits for every element to succeed; one failed element blocks merge. Where concurrency is permitted but `%1` was mistakenly set, obtain authorization and modify only the **specific array ID** with `scontrol update JobId=ID ArrayTaskThrottle=...`; 0 removes the throttle, subject to local Slurm version. The scheduler still controls concurrency. A 376GiB node cannot fit two identical 200G requests. Reducing memory can improve dual-GPU node throughput only after a pilot demonstrates safety; do not arbitrarily lower RAM.

### Merging and correctness
- Every shard must be COMPLETED 0:0, show normal OUTCAR termination and EDIFF reached, contain a complete EIGENVAL, consistent actual NELECT/NKPTS/NBANDS/spin, original k-point order (equivalent modulo reciprocal lattice vectors), and consistent source CHGCAR hash. Compare all repeated-point pairs, both spins, all bands, target band indices and the specified EF window.
- Default `--bands` covers every band (strict mode). For explicitly limited scientific targets, select band indices and an energy window. Outside-target violations are warnings; retain original values, never interpolate to repair them. The 0.05 eV tolerance is a historical coarse-screening example, not universal. Choose according to scientific accuracy and report measured maximum differences. Repeated-point agreement is not a guarantee of absolute accuracy along the path; cross-check independent CPU/GPU or higher-NBANDS pilots.
- Merged EIGENVAL is for band dispersion only. Occupations belong to individual shards, artificial weights are not global SCF weights, and EF comes from source SCF. Never integrate DOS, total charge or total energy from it. PROCAR/vasprun.xml remain per shard; read projected bands in original k order. DOS/PDOS requires a suitable uniform mesh. Never concatenate independent SCFs/MMNs or directly stitch partial wavefunctions into Wannier data.
- The script deliberately refuses to overwrite output. Diagnose failed shards, archive their OUTCAR/EIGENVAL/vasp.out and other outputs after the job stops, preserving original inputs and provenance. Resubmit only missing task indices (e.g. `--array=3,5`); already successful shards are revalidated and skipped. New merge must depend on the new job ID and revalidate old successful shards. Archive any failed merge output directory and use a new OUT.

## 6. Dependencies and recovery (critical safeguards)
```bash
sacct -X -j ID1,ID2 -o JobID,JobName%25,State,ExitCode,Elapsed,Start,End
sacct -j ID -o JobID,State,Elapsed,AllocCPUS,ReqMem,MaxRSS,TotalCPU,AllocTRES%60
sstat -j ID.batch --format=JobID,AveCPU,MaxRSS,MaxVMSize
scontrol show job -o ID
```
SCF → INTERFACE and SCF → BAND can ordinarily run independently. If the project intentionally gates interface on BAND validation, preserve that dependency. Before replacing old BAND, confirm downstream jobs are still PENDING and verify dependencies and permissions. With authorization, hold downstream jobs first, record old dependencies and ensure canceling old jobs will not trigger `kill_invalid_depend` (safely remove the obsolete dependency while holding the job if necessary). Submit the replacement, set new afterok, verify and release. Never clear unrelated scientific dependencies or modify running jobs. If downstream jobs were already CANCELLED by the old dependency, resubmit only those downstream jobs and genuinely missing children. Never use `scancel -u "$USER"`. Save job IDs, working directories and states before and after each action. `SLURM_SUBMIT_DIR` is the cwd at submission; `--chdir` sets initial job cwd. A script containing `cd "$SLURM_SUBMIT_DIR"` overrides --chdir, which caused the historical A2 OUTCAR-not-found failure. The template checks actual cwd using STAGE_DIR.

## 7. Troubleshooting matrix
| Symptom | Inspect first | Resolution |
|---|---|---|
| CPU OOM / exit 137 / oom-kill | All sacct steps, slurmstepd, MaxRSS, ReqMem | MaxRSS is usually the maximum sampled task RSS, not aggregate RSS. Check cgroup peak if readable; increase host RAM or reduce ranks/adjust KPAR and retest. Multiplying per-rank MaxRSS by ranks is not an exact measurement |
| CUDA_ERROR_OUT_OF_MEMORY / cuMemAlloc | Actual VRAM, GPU type, GPU per rank, nvidia-smi logs | Reduce fixed-potential BAND shard size or use larger-VRAM GPU; more host RAM does not directly fix GPU OOM; multiple GPUs do not necessarily distribute VRAM |
| Missing device symbol / cc70 | Full stderr, compilation targets, ldd, actual GPU | Use compatible build or recompile relevant modules/libraries; cc60/80/90-only binary is not guaranteed to run on V100 |
| MPI/hwloc/PMIx error | mpirun path, libmpi, srun mpi list, binding | Restore correct environment/launcher, follow site policy; do not blindly mix system MPI |
| SCF hits NELM without convergence | OSZICAR/OUTCAR dE, magnetism, charge/mixing | Verify initial state and restart files; adjust ALGO/mixing/NELM when justified and document new configuration; never fabricate run.ok |
| Correct header but truncated body | Normal termination, full parsing, size/quota | Archive and rerun; do not rely on ls or headers alone |
| Highest bands differ at repeated k-points | Target window/bands, worst band/spin, NBANDS | Check high-empty-band convergence and NBANDS padding; cross-check one k-point; low-energy acceptance cannot certify every high band |
| grep OUTCAR: no such file | pwd, WorkDir, SLURM_SUBMIT_DIR, paths | Fix prep/path, reuse completed AMN/MMN/EIG, do not rerun VASP |
| Many jobs PENDING Priority | sprio, sshare, association | Choose reasonable walltime, fewer nodes and smaller validated RAM requests, compatible candidate partitions and independent small jobs; no guaranteed priority gain |
| BAND/merge failure cancels dependencies | sacct, Dependency, job manifest | Replace failed shards and merge only; safely rebind downstream jobs that have not started |
| W90 slow after hr written | wout timing, tb/u/wsvec file timestamps, disk | May be plotting/output rather than stalled SCF; hr alone does not establish completion |

## 8. Queue costs and resource accounting
- Request minima based on pilots and maxima on node capacity and policy. Leave reasonable memory margin (e.g. 20–40% above measured peak, adjusted for variability). Use measured runtime quantiles plus startup/I/O/restart buffer for walltime; do not default to 48h for small tasks. Runtime estimates are not guarantees. Too-short limits cause TIMEOUT. Relaxation/SCF short chained jobs require validated checkpoint/STOPCAR procedures. STOPCAR does not guarantee every output is restartable; check WAVECAR/CHGCAR completeness. Failed BAND shards usually can simply be rerun.
- Use multiple partitions only when resources, account and software are compatible. `-p p1,p2` does not launch two copies. Avoid pinning individual nodes unless architecture or validated memory requirements demand it; prefer site features with `--constraint`. Request exclusive nodes only when necessary.
- Use `sacct -X` for top-level allocations including array elements; do not double count .batch/.extern steps. Allocated CPU hours = AllocCPUS×ElapsedRaw/3600. Approximate CPU utilization = TotalCPU/(AllocCPUS×Elapsed), avoiding duplicate records. Allocated GPU hours = GPU count in AllocTRES×ElapsedRaw/3600 (typed and untyped GRES are two representations of the same resource, not additive). Actual GPU utilization requires NVML/nvidia-smi or enabled GPU accounting. Requests/allocations are not actual utilization.
- Queue time is Submit→Start, including dependency waiting. Eligible→Start distinguishes eligible scheduling delay from dependency/eligibility delay. Fair-share, priority weights and billing TRES are site-specific; a single fair-share number cannot predict exact start time. Concurrency control, appropriately short jobs and compatible partitions may help backfill, but this is not a universal rule.

## 9. Final acceptance and delivery
Read-only scientific checks: SCF/RELAX physical convergence, every BAND shard and merge, both W90 spins with `All done` and hr (plus tb/u/wsvec/checkpoint when required). sacct COMPLETED 0:0 is only the first layer. Record usable energy windows, units, magnetic state, k mesh, projection orbitals, frozen windows and actual convergence status for each dataset. Preserve job manifest, source hashes, versions and reports. Distinguish screening, production, failure, deliberate cancellation and not submitted. Do not submit new jobs without further authorization.

## References (official documentation; verify against local versions when migrating)
- Slurm sinfo https://slurm.schedmd.com/sinfo.html ; scontrol https://slurm.schedmd.com/scontrol.html ; sbatch https://slurm.schedmd.com/sbatch.html ; job arrays https://slurm.schedmd.com/job_array.html ; sacct https://slurm.schedmd.com/sacct.html ; GRES https://slurm.schedmd.com/gres.html ; backfill https://slurm.schedmd.com/slurm.conf.html
- VASP GPU ports https://vasp.at/wiki/GPU_ports_of_VASP ; parallelization https://vasp.at/wiki/Optimizing_the_parallelization ; NCORE https://vasp.at/wiki/NCORE ; KPAR https://vasp.at/wiki/KPAR ; ICHARG https://vasp.at/wiki/ICHARG ; LMAXMIX https://vasp.at/wiki/LMAXMIX ; DFT band structure https://vasp.at/wiki/Band-structure_calculation_using_density-functional_theory
- Wannier90 documentation https://wannier90.readthedocs.io/
