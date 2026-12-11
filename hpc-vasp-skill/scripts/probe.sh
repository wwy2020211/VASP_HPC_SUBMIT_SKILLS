#!/usr/bin/env bash
set -uo pipefail
p=${1:-}; n=${2:-}; u=${USER:?}
run(){ printf '\n===== %s =====\n' "$*"; "$@" || echo "Unavailable or denied: $*" >&2; }
run hostname
run date -Is
run sinfo -o '%20P %8a %12l %6D %8t %16C %10m'
a=(); [[ -z $p ]] || a=(-p "$p")
run sinfo -N "${a[@]}" -o '%20N %20P %10t %16C %10m %10e %30G %40f'
run squeue -u "$u" -o '%.18i %.18P %.25j %.8T %.10M %.10l %.5D %R'
run squeue --start -u "$u"
run sprio -u "$u"
run sshare -u "$u" -l
run sacctmgr -nP show assoc where user="$u" format=Cluster,Account,User,Partition,QOS,DefaultQOS,MaxJobs,MaxSubmit
run scontrol show partition
run scontrol show reservation
if [[ -n $n ]]; then run scontrol show node "$n"; fi
printf '\n===== Scheduler configuration =====\n'
scontrol show config | grep -Ei 'SelectType|SchedulerType|SchedulerParameters|PriorityType|PriorityWeight|AccountingStorageEnforce|JobAcctGatherType' || true
run df -h .
run df -i .
