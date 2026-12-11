#!/usr/bin/env bash
# sbatch with --nodes=1 --ntasks=1 --gres=SITE_GPU:1 etc. Config and root absolute.
set -euo pipefail
# Slurm copies scripts into spool; pass SKILL_SCRIPTS explicitly when submitted.
here=${SKILL_SCRIPTS:?export SKILL_SCRIPTS absolute path before sbatch}
cfg=$(realpath "${1:?config}"); root=$(realpath "${2:?parts root}"); group=${3:-2}
source "$cfg"; source "${GPU_ENV:?}"
[[ ${SLURM_NTASKS:-1} == 1 && $group =~ ^[1-9][0-9]*$ ]]
[[ -x ${GPU_VASP:?} && -n ${CUDA_VISIBLE_DEVICES:-} ]]
export OMP_NUM_THREADS=${GPU_OMP:-1} OPENBLAS_NUM_THREADS=1 MKL_NUM_THREADS=1
[[ $OMP_NUM_THREADS -le ${SLURM_CPUS_PER_TASK:-1} ]]
nvidia-smi
mapfile -t parts < "$root/parts.txt"
start=$(( (SLURM_ARRAY_TASK_ID-1)*group )); (( start >= 0 && start < ${#parts[@]} ))
for ((i=start;i<start+group && i<${#parts[@]};i++)); do
    part=${parts[i]}; cd "$root/$part"
    python3 "$here/band.py" check "$root" "$part"
    if [[ -f run.ok ]]; then python3 "$here/band.py" check "$root" "$part" --done; continue; fi
    [[ ! -e OUTCAR && ! -e EIGENVAL && ! -e vasp.out ]] || { echo "Partial results in $PWD: archive first, then resubmit failed task"; exit 2; }
    echo "$(date -Is) job=$SLURM_JOB_ID part=$part host=$(hostname)"
    case "${GPU_LAUNCH:-srun}" in
      srun) srun --mpi="${SRUN_MPI:-pmix}" -n1 "$GPU_VASP" > vasp.out 2>&1;;
      mpirun) mpirun -np 1 "$GPU_VASP" > vasp.out 2>&1;;
      *) exit 2;;
    esac
    python3 "$here/band.py" check "$root" "$part" --done
    date -Is > run.ok
done
