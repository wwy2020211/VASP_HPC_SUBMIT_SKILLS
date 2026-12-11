#!/usr/bin/env bash
# sbatch ... --chdir=/absolute/new-stage-dir run-stage.sh CONFIG MODE [SPIN]
# MODE: cpu-scf | gpu-scf | cpu-relax | gpu-relax | cpu-interface | w90
set -euo pipefail
cfg=$(realpath "${1:?config}"); mode=${2:?mode}; spin=${3:-}
source "$cfg"
# Slurm starts at --chdir (or submission cwd). Never override with SLURM_SUBMIT_DIR.
: "${STAGE_DIR:?export STAGE_DIR=absolute intended directory before sbatch}"
[[ $(realpath "$PWD") == $(realpath "$STAGE_DIR") ]] || { echo 'Wrong work directory'; exit 2; }
[[ $mode == w90 || ! -e run.ok ]] || { echo 'Already marked successful; verify before rerun'; exit 2; }
[[ ! -e OUTCAR && ! -e vasp.out ]] || [[ $mode == w90 ]] || { echo 'Existing output: use clean restart directory'; exit 2; }
n=${SLURM_NTASKS:-1}; c=${SLURM_CPUS_PER_TASK:-1}
case "$mode" in
 cpu-*) source "${CPU_ENV:?}"; exe=${CPU_VASP:?}; launch=${CPU_LAUNCH:-srun}; omp=${CPU_OMP:-1};;
 gpu-*) source "${GPU_ENV:?}"; exe=${GPU_VASP:?}; launch=${GPU_LAUNCH:-srun}; omp=${GPU_OMP:-1}; nvidia-smi; [[ -n ${CUDA_VISIBLE_DEVICES:-} ]] || { echo 'No visible GPU allocation'; exit 2; };;
 w90) source "${W90_ENV:?}"; exe=${W90:?}; omp=1;;
 *) exit 2;;
esac
[[ -x $exe && $omp -le $c ]]
export OMP_NUM_THREADS=$omp OPENBLAS_NUM_THREADS=1 MKL_NUM_THREADS=1
printf 'job=%s node=%s cwd=%s exe=%s ranks=%s threads=%s\n' "${SLURM_JOB_ID:?}" "$(hostname)" "$PWD" "$exe" "$n" "$omp"
if [[ $mode == w90 ]]; then
 [[ $spin == 1 || $spin == 2 ]]; [[ $n == 1 ]]; seed=wannier90.$spin
 for ext in win amn mmn eig; do test -s "$seed.$ext"; done
 [[ ! -e $seed.wout && ! -e ${seed}_hr.dat ]] || { echo 'Use a fresh Wannier output directory'; exit 2; }
 "$exe" "$seed"; grep -q 'All done' "$seed.wout"; test -s "${seed}_hr.dat"
 date -Is > "$seed.ok"; exit 0
fi
for f in INCAR POSCAR POTCAR KPOINTS; do test -s "$f"; done
# Input tags are prepared explicitly by the user; no silent physics changes.
sha256sum INCAR POSCAR POTCAR KPOINTS > "inputs-${SLURM_JOB_ID}.sha256"
case "$launch" in
 srun) srun --mpi="${SRUN_MPI:-pmix}" -n "$n" "$exe" > vasp.out 2>&1;;
 mpirun) mpirun -np "$n" "$exe" > vasp.out 2>&1;;
 *) exit 2;;
esac
grep -q 'General timing and accounting' OUTCAR
case "$mode" in
 *-scf) grep -q 'aborting loop because EDIFF is reached' OUTCAR; test -s CHGCAR; test -s WAVECAR;;
 *-relax) grep -q 'reached required accuracy' OUTCAR; test -s CONTCAR;;
 cpu-interface) for s in 1 2; do for e in amn mmn eig; do test -s "wannier90.$s.$e"; done; done
   echo 'Interface generated; validate dimensions and SCF eigenvalues separately before downstream use'; date -Is > interface.generated; exit 0;;
esac
date -Is > run.ok
