# Slurm HPC 操作手册：从资源发现到可用计算结果

## 0. 优先级：科学正确性 > 到结果的时间 > 资源用量
对每个候选资源估计 T = 排队 + 计算 + I/O + 后处理 + 失败重试风险。并行 DAG 取关键路径，不把所有分支时间相加。比较同样物理设置的 pilot；记录排队与运行时间，而非仅比较 GPU 型号。不同集群账单按本地规则计算，不能假设 GPU 小时=CPU 小时。

## 1. 资源侦察（只读）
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
- `%C` = allocated/idle/other/total CPUs；`%m` = 配置主机内存 MiB；`%e` = 操作系统报告可用内存，不是 Slurm 可分配内存；`%G` 是配置 GRES，不是剩余 GPU。
- 用 `CPUAlloc/CPUEfctv`、`RealMemory/AllocMem`、`CfgTRES/AllocTRES`（及 GresUsed，若版本提供）估算可分配资源。节点还可能被 reservation、backfill 计划、分区限制或共享规则约束。按节点名去重；同一节点在多个分区显示不代表多个节点。
- `idle` 不一定可用，`mix` 往往有可用 CPU/GPU；`down/drain/maint/reserved/planned` 需检查原因。节点看上去满载也不等于所有卡都在计算，反之空闲显存不代表有 GRES 可分配。只有获得 GPU 分配后才查询真实可见卡，不能借用其他人的设备。
- 分区限制、账户关联、QOS、MaxJobs/MaxSubmit/GrpTRES、默认 GPU/CPU 绑定/独占政策，都需确认。历史上的某次成功不代表永久授权。`--test-only` 返回估计而非保证；若允许，用短时真实 pilot 验证。
- `Priority`：检查 fair-share/age/job size/QOS 等；`Resources`：需要的 CPU+内存+GPU 同时满足；`Dependency`：查前置任务；`DependencyNeverSatisfied`：修复或重新提交依赖；`AssocMax...`/`QOSMax...`：缩小并发或联系管理员，不绕过限制。

### GPU 设备确认（只在已分配计算节点内）
```bash
nvidia-smi -L
nvidia-smi --query-gpu=index,name,memory.total,memory.used,utilization.gpu,driver_version --format=csv
nvidia-smi topo -m
printf '%s\n' "${CUDA_VISIBLE_DEVICES:-unset}"
command -v mpirun; mpirun --version
ldd "$GPU_VASP" | grep -Ei 'not found|mpi|cuda|acc|nvhpc'
# 若安装 cuobjdump，仅作静态检查，不能代替真实功能测试
cuobjdump --list-elf "$GPU_VASP" | head -40
```
GPU 架构：P100=cc60；V100/V100S=cc70；A100=cc80；H100/H200=cc90。实际卡容量和版本需实测；P100 常见12/16GB、V100 16/32GB、V100S 32GB、A100 40/80GB、H200 141GB；不从型号推断可用显存。可执行程序、链接的库和 GPU 功能路径都必须包含适配架构。`nvidia-smi` 的 CUDA version 是驱动支持上限，不是程序实际使用 toolkit 版本。

## 2. 分类与资源组合
|任务|首选|起步配置（非万能参数）|注意|
|---|---|---|---|
|大体系弛豫、SCF|兼容 GPU 或 CPU|单GPU+1 rank+1–4 CPU；CPU 16–32 ranks pilot|SCF/离子步耦合，不按 k 点独立拆分|
|普通半局域固定势 BAND|单 GPU 分片|1 rank/GPU，KPAR=1，NCORE=1，15 k/片起测|按实测显存改变片大小|
|多 GPU 单任务|已验证有收益才选|rank 数=GPU 数；KPAR 为 ranks 因数且 ≤NKPTS|通信、复制、显存、拓扑及实际 NBANDS|
|Wannier VASP interface|CPU W90 专用 build|16 ranks、KPAR=1、NCORE=1，大内存 pilot|AMN/MMN 可产生 OOM；不能假设普通 GPU build 支持|
|DP投影/EG解纠缠/MLWF|CPU W90|每 spin 1 CPU、OMP/BLAS=1，8–12G 起测|大体系按矩阵规模重新估算；W90 MPI build 另测|
|merge、文件验收|小 CPU|1–2 CPU、4–8G 起测|I/O 和文件大小可能主导|
|Bader、PDOS、局域 Hamiltonian|CPU|单独测试 I/O/RAM/并行性|不因节点带GPU就申请卡|

所谓纯 GPU 任务也需要主机 CPU、内存、MPI 和 I/O；不存在完全不占 CPU 的 VASP 作业。若 GPU 分区允许 CPU-only，申请 `--ntasks=... --cpus-per-task=... --mem=...`，不带 `--gres` / `--gpus`，检查实际 AllocTRES 没有 GPU；禁止通过违规方式挤占卡或独占节点。对多个独立任务，可让 scheduler 把 CPU-only 小作业和 GPU 作业安排在同节点，前提是共享政策和 CPU/RAM 足够。不要自己在已分配 GPU 作业之外启动进程。

CPU：传统纯 MPI 设置 `OMP_NUM_THREADS=1`，NCORE/KPAR 按 rank 因数、k点数及内存测试，避免同时设置 NPAR；并非 ranks 越多越快。GPU：默认每 GPU 一个 MPI rank，NCORE=1，先 KPAR=1 或可整除的 KPAR；OMP=1 baseline，再测 2/4 threads（编译需 OpenMP 支持）；`--cpus-per-task=4` 不意味着程序自动用四核。MPI launcher 选择与 build 匹配的 `srun --mpi=pmix` 或 `mpirun`，不要盲用两层 MPI。绑定先遵守站点政策；本案例 mpirun --bind-to none 是特定环境的修复，不是通用最佳配置。

## 3. 提交前预检与 pilot
1. 科学参数：POSCAR/POTCAR 元素顺序、ZVAL、NELECT、ISPIN/SOC、MAGMOM、U、GGA、ENCUT、k 网格、NBANDS、LMAXMIX、FFT 格点、算法、EDIFF、输出开关。性能实验只动资源参数；实际 NBANDS 可能因 ranks 自动上调，须从 OUTCAR 核验。DFT+U 的固定密度 BAND 需要 SCF 已经按正确 LMAXMIX 写 CHGCAR（d=4、f=6，依赝势决定）。
2. 二进制：CPU/GPU 版与接口版区分；VASP 版本、编译选项、CUDA/NVHPC、MPI ABI、动态库和 GPU cc 架构。不要让 module 自动覆盖正确环境。先验证真实小计算；仅 `vasp --version` 成功不代表 GPU kernel/接口成功。
3. 文件来源：收敛 SCF 的 CHGCAR/WAVECAR，确实属于同结构、赝势、设置；WAVECAR 还需兼容 k 点、spin、NBANDS、基组及二进制。不同 k 路径不要重用不兼容 WAVECAR。使用新目录、绝对路径；源文件完成后冻结。软链接适合只读的大矩阵，不可对源 CHGCAR/WAVECAR 原地写入。
4. 资源：节点总内存和显存分别核对，检查配额 `df -h .; df -i .` 及站点 quota 命令。CPU OOM 看实际 cgroup/step 和各 rank；MMN 大约按 `NK × Nneighbor × NB^2` 规模增长，AMN 约 `NK × NB × NW`，hr 约 `NR × NW^2`。文本文件大小不是峰值 RAM。W90 写 tb/u/wsvec 可能比计算时间更长。
5. Pilot：短时、独立目录、真实同规模或可代表的子任务。记录提交/开始/结束、EDIFF、GPU 峰值、RAM、NBANDS、CPU/卡占用、是否写全。固定势 BAND 可用 1–3 个 k 点先验证正确性，再 15 点测显存/时间。SCF 的缩小 k 点 pilot 仅供性能/兼容性，不可代替生产 SCF。不要让不收敛的短时 pilot 自动触发生产。
6. `--test-only` 示例（不提交）：
```bash
sbatch --test-only -p "$CPU_PARTITIONS" -N1 -n1 -c1 --mem=12G -t 00:30:00 --wrap='hostname'
sbatch --test-only -p "$GPU_PARTITIONS" --gres="$GPU_GRES" -N1 -n1 -c4 --mem=100G -t 00:30:00 --wrap='hostname'
```
若需要真实最小 GPU 探测、且用户允许：相同资源旗标改成 `sbatch --wrap='hostname; nvidia-smi -L; nvidia-smi'`（小 walltime），记录 job ID；这仅证明资源/环境能启动，不证明 VASP 可跑。真正 pilot 用下面 stage/BAND 模板。

## 4. 通用 stage 提交模板
`cluster.env.example` 拷到本机 `cluster.env` 后填写实际环境、可执行文件路径、分区；下面所有路径均以用户实际目录替换。每个 stage 独立新目录、输入准备好，提交命令显式写资源，禁止直接沿用旧 A100/H200 的 SBATCH 默认值。
```bash
SKILL=/absolute/path/hpc-vasp-skill
CFG=/absolute/path/cluster.env
source "$CFG"
D=/absolute/path/new_scf
export STAGE_DIR="$D"
sbatch --parsable -p "$CPU_PARTITIONS" -N1 -n16 -c1 --mem=200G -t 08:00:00 \
  --chdir="$D" -o "$D/slurm-%j.out" -e "$D/slurm-%j.err" \
  "$SKILL/scripts/run-stage.sh" "$CFG" cpu-scf
# 或 GPU SCF（不要两套在同一目录同时提交）
sbatch --parsable -p "$GPU_PARTITIONS" --gres="$GPU_GRES" -N1 -n1 -c4 --mem=100G -t 04:00:00 \
  --chdir="$D" -o "$D/slurm-%j.out" -e "$D/slurm-%j.err" \
  "$SKILL/scripts/run-stage.sh" "$CFG" gpu-scf
# 以上 mem/time 是起步示例，必须由 pilot/节点规格替换。
# W90: 每 spin 独立输出；同目录可并行，输入矩阵须冻结，输出文件名不得冲突
W=/absolute/path/new_wannier
for spin in 1 2; do
  STAGE_DIR="$W" sbatch --parsable -p "$CPU_PARTITIONS" -N1 -n1 -c1 --mem=12G -t 02:00:00 \
    --job-name="w90_s$spin" --chdir="$W" -o "$W/w90-%j.out" -e "$W/w90-%j.err" \
    "$SKILL/scripts/run-stage.sh" "$CFG" w90 "$spin"
done
```
模板不自动编辑 INCAR、续跑或取消任务。SCF 要显式设 LWAVE/LCHARG true 才满足模板验收；RELAX 需要力/能量收敛标记。接口常用已验证 SCF WAVECAR，保留其 k 点次序与 NBANDS；特定 case 使用 ISTART=1, ICHARG=0, ALGO=None, NELM=1, LDIAG=.FALSE. 及 LWANNIER90/LWRITE_MMN_AMN；具体版本/体系须确认，不能通用照抄。接口固定波函数过程不一定出现 EDIFF 标记，不能用普通 SCF 收敛标准判定。模板仅生成 interface.generated；用完整矩阵校验（下节）后再释放 W90。

### Wannier 接口验收
```bash
for s in 1 2; do
  head -2 wannier90.$s.amn
  head -2 wannier90.$s.mmn
  awk 'END{print NR}' wannier90.$s.eig
done
```
AMN header = NB有效、NK、NW；MMN header = NB有效、NK、近邻数；EIG 行数=NB有效×NK（每 spin）。完整解析应验证每个索引覆盖、数值有限、MMN block 与邻居映射、AMN 行数 NB×NK×NW、EIG 和 SCF 对应态一致、实际 k 点顺序（不能用自造网格顺序替代 IBZKPT）。检查 `.win` 的 unit_cell_cart/atoms_frac/mp_grid/kpoints 与接口文件一致。DP 等维投影 num_iter=0 无解纠缠；EG 需要检查 frozen 窗口每 k 点态数 ≤NW、outer 窗口每 k 点至少 NW。程序正常退出不代表迭代优化充分收敛。A/B DIS10 为初筛。

## 5. 固定密度 BAND 并行：12×15 的可复制操作
适用普通共线半局域 DFT(+U)，SCF 已完成且固定 CHGCAR。不要用于一般 HSE、依赖完整 k mesh 的算法、SOC/非共线（当前脚本不支持）或 Wannier MMN 的拼接。每片只求固定势本征值，独立可重算。按原线性路径的顺序保留重复端点，不排序、不删除、不平均。

### 准备
base 目录中有 POSCAR/POTCAR/INCAR/KPOINTS；SCF 目录有 POSCAR/POTCAR/INCAR/OUTCAR/CHGCAR。BAND INCAR 明确 `ICHARG=11, ISTART=0, ISPIN=2, ISYM=-1, NSW=0, NCORE=1, KPAR=1, LWAVE=.FALSE., LCHARG=.FALSE., NBANDS, NELECT`；关闭 W90 接口/HSE/其他写源文件的开关。科学参数与 SCF 一致；模板保守地要求若干 tag 文本等价（显式/默认不同也会拒绝，需人工确认而非删除检查）。分片脚本接受 reciprocal line-mode 或明确 reciprocal k 点序列。
```bash
SKILL=/absolute/path/hpc-vasp-skill
export SKILL_SCRIPTS="$SKILL/scripts"
CFG=/absolute/path/cluster.env
source "$CFG"
BASE=/absolute/path/band_input
SCF=/absolute/path/converged_scf
PARTS=/absolute/path/new_band_parts
OUT=/absolute/path/new_band_merged
# 大文件 SHA256/后处理放到合适的计算节点；下列为已经获准的执行环境中的命令。
python3 "$SKILL_SCRIPTS/band.py" prepare "$BASE" "$SCF" "$PARTS" --size 15
```
180 k 点 → 12 片，每片15点。6个 array task，每个独立获得1 GPU，顺序跑两片（2×15，不是一个30点 VASP）。6卡可同时开跑；也可以 12 task 每个1片，或按配额限流。若片太大 OOM，改为更小片；若启动成本占主导，测试大一点片。保留相邻分片重复 k 点（源路径若无重复点，需要额外设计 overlap pilot 验证）。

### 提交（已完成 SCF）
```bash
group=2
nparts=$(wc -l < "$PARTS/parts.txt")
ntasks=$(( (nparts+group-1)/group ))
# pilot 成功后填写 walltime/RAM；此处复现历史资源请求，不是通用最优值。
a=$(sbatch --parsable --job-name=band_gpu -p "$GPU_PARTITIONS" --gres="$GPU_GRES" \
    -N1 -n1 -c4 --mem=200G -t 06:00:00 --array="1-$ntasks" \
    --chdir="$PARTS" -o "$PARTS/gpu-%A_%a.out" -e "$PARTS/gpu-%A_%a.err" \
    "$SKILL_SCRIPTS/run-band-array.sh" "$CFG" "$PARTS" "$group")
a=${a%%;*}; [[ $a =~ ^[0-9]+$ ]] || exit 1
printf 'array\t%s\n' "$a" >> "$PARTS/jobs.tsv"
# merge 的 shell 命令用数组安全引用；--bands 是 1-based VASP band indices。
# 113–336 仅适合本案例 DP224；其他体系必须改为真实目标区间。
printf -v cmd '%q ' python3 "$SKILL_SCRIPTS/band.py" merge "$PARTS" "$OUT" --bands 113 336 --window 5 --tol 0.05
m=$(sbatch --parsable -p "$CPU_PARTITIONS" -N1 -n1 -c1 --mem=4G -t 00:30:00 \
    --job-name=band_merge --dependency="afterok:$a" --kill-on-invalid-dep=yes \
    --chdir="$PARTS" -o "$PARTS/merge-%j.out" -e "$PARTS/merge-%j.err" --wrap="$cmd")
printf 'merge\t%s\n' "$m" >> "$PARTS/jobs.tsv"
```
若尚未完成 SCF，prepare 需要等 SCF 成功之后进行（不要提前 hash 正在写的 CHGCAR）。可把 prepare 作为 afterok SCF 小作业，之后经用户确认再提交数组；若用自动 DAG，需动态读取已验证 manifest，不能用未生成的文件算分片数。Slurm array `afterok:<array_id>` 等所有元素成功；个别任务失败时不会触发合并。若集群允许并发但原先误设 `%1`，可经授权对**明确 array ID**调整 `scontrol update JobId=ID ArrayTaskThrottle=...`；0 表示解除 throttle（以本站版本为准）。并发度仍由 scheduler 决定。200G/片在376GiB 节点上无法容纳两个同样申请，减少到经 pilot 证明安全的内存才可能增加双卡节点吞吐；不能凭空减 RAM。

### 合并与正确性
- 每片必须 `COMPLETED 0:0`，OUTCAR 正常结束 + EDIFF reached，EIGENVAL 完整，实际 NELECT/NKPTS/NBANDS/spin 一致，所有 k 点按原顺序（模倒格矢等价），源 CHGCAR hash 一致。重复点比较所有组合、两自旋、全带和研究目标区间及 EF±指定窗。
- 缺省 `--bands` 是全部能带，严格模式；若明确只研究部分能带，可指定目标 band index 和能窗，外带超阈值只警告并保留原始值，绝不插值修补。阈值0.05 eV只是历史粗筛例子，不适用于所有精度要求；应按研究需要设定，报告实际最大误差。重复点通过不保证全路径绝对精度，要与独立 CPU/GPU pilot 或高 NBANDS 检查交叉验证。
- merged EIGENVAL 仅用于能带色散；occupation 是各片的，人工权重不是全局 SCF 权重；EF 取原 SCF。不得据此积分 DOS、总电荷、总能量。PROCAR/vasprun.xml 保留分片，投影能带需按 k 序读取每片。DOS/PDOS 使用合适均匀网格。不可拼接独立 SCF 或 MMN，也不能对独立部分波函数直接拼 Wannier。
- 脚本故意不自动覆盖输出。失败分片先查日志，在停止后归档该片的 OUTCAR/EIGENVAL/vasp.out 及其余输出，保留原输入和来源；只重新提交缺失 task index（如 `--array=3,5`），其已成功片会重新验收后跳过。新的 merge 必须依赖新 job ID，旧成功片也会再验收。merge 失败输出目录若存在先归档，用新 OUT。

## 6. 依赖与恢复（关键防事故）
```bash
sacct -X -j ID1,ID2 -o JobID,JobName%25,State,ExitCode,Elapsed,Start,End
sacct -j ID -o JobID,State,Elapsed,AllocCPUS,ReqMem,MaxRSS,TotalCPU,AllocTRES%60
sstat -j ID.batch --format=JobID,AveCPU,MaxRSS,MaxVMSize
scontrol show job -o ID
```
SCF → INTERFACE 与 SCF → BAND 本来可独立并行；若项目工作流特意要求 BAND 验证作为 gate，则保留。替换旧 BAND 时，确认下游仍 PENDING、依赖及权限正确；用户授权后先 hold 下游，记录旧依赖，确保旧依赖的取消不会触发 `kill_invalid_depend`（必要时先安全移除旧依赖且保持 hold），再替换/提交新作业，写入新 afterok，复核后 release；不能清除其他科学依赖，也不能修改正在运行作业。若下游已经因旧依赖 CANCELLED，只重提该下游及确实缺失的子任务。禁止 `scancel -u "$USER"`。所有动作前后保存 job ID、工作目录、状态。`SLURM_SUBMIT_DIR` 是提交时 cwd，`--chdir` 是作业起始目录；脚本 `cd "$SLURM_SUBMIT_DIR"` 会覆盖 --chdir，历史 A2 因此读不到 OUTCAR。模板通过 STAGE_DIR 检查实际 cwd。

## 7. 故障排查矩阵
|现象|先查|处理|
|---|---|---|
|CPU OOM / exit 137 / oom-kill|sacct 全步骤、slurmstepd、MaxRSS、ReqMem|MaxRSS 通常是单任务最大采样，不是总 RSS；检查 cgroup 峰值（若可读），增加主机内存或减 rank/调整 KPAR，重新测；不能把每 rank MaxRSS 简单乘 ranks 当精确值|
|CUDA_ERROR_OUT_OF_MEMORY / cuMemAlloc|实际 GPU 显存、卡型、每 rank GPU、nvidia-smi 日志|固定势 BAND 减 k/片，改更大显存 GPU；CPU RAM 增加不能直接解决 GPU OOM；多卡不一定分摊显存|
|缺 device symbol / cc70|完整 stderr、编译 target、ldd、实际 GPU|换相匹配的 build 或重编译相关模块/库；仅支持 cc60/80/90 的二进制不保证在 V100 工作|
|MPI/hwloc/PMIx 错|mpirun 路径、libmpi、srun mpi list、绑定|切回正确 env/launcher，遵守 site policy；不要盲混系统 MPI|
|SCF 到 NELM 未收敛|OSZICAR/OUTCAR dE、磁性、charge/mixing|先核实初始状态、重启文件；必要时有依据调整 ALGO/mixing/NELM，记录新物理配置；不伪造 run.ok|
|文件头对但中途截断|正常结束、全量解析、尺寸/磁盘 quota|归档、补算；不只看 ls 或 header|
|重复 k 点最高带偏差|目标窗、目标 band、最坏 band/spin、NBANDS|检查高未占据带收敛和 NBANDS padding，做一 k 点对照；不能因低能通过而认证所有高带|
|grep OUTCAR no such file|pwd、WorkDir、SLURM_SUBMIT_DIR、路径|修 prep/路径，复用已完成 AMN/MMN/EIG，不重跑 VASP|
|大量 PENDING Priority|sprio、sshare、association|合理缩短 walltime，减少多节点/大内存需求，开放合规候选分区，提升独立小任务吞吐；不能保证优先级提升|
|BAND/merge 失败，依赖取消|sacct、Dependency、job manifest|只替换失败分片和 merge，安全重绑未开始下游|
|W90 很慢但已写 hr|wout timing、tb/u/wsvec 文件时间、磁盘|可能在 plotting/output；不是 SCF 卡死。不要仅凭 hr 出现认定完成|

## 8. 排队成本与资源记账
- 申请资源下限来自 pilot、上限来自节点和用户政策；内存留有合理余量（如测得峰值后加20–40%，按波动调整），walltime 用测得分位数+启动/I/O/续算缓冲，不要为小作业默认申请48h。预期耗时不保证；过短会造成 TIMEOUT，弛豫/SCF 有经过验证的 checkpoint/STOPCAR 流程才可用短链式作业。STOPCAR 不保证所有文件可续跑，检查 WAVECAR/CHGCAR 完整；BAND 失败片通常直接重跑。
- 多分区只限资源/账户/软件均兼容时，`-p p1,p2` 不会同时启动两次。避免硬绑单节点，除非架构或已验证的内存要求；`--constraint` 优先使用本站 feature。大节点独占只在确有需求时申请。
- `sacct -X` 看顶层 allocation，含数组元素；不要再把 `.batch/.extern` 等 step 加入资源总量。CPU allocated hours = AllocCPUS×ElapsedRaw/3600；CPU utilization 约 TotalCPU/(AllocCPUS×Elapsed)，要排除重复统计；GPU allocated hours = AllocTRES 中 GPU 数×ElapsedRaw/3600（typed/untyped 是同一资源的两种表达，不相加）。GPU 实际利用率需 NVML/nvidia-smi 或已启用的 GPU accounting；资源申请/分配不是实际利用。
- 排队时间 Submit→Start（依赖等待也包含在内）；需要 Eligible→Start 区分依赖/资格等待。公平份额、优先级权重、计费 TRES 是站点规则，不能从一个 fair-share 数字推断精确何时启动。限制并发、适当短任务与可接受分区有助 backfill，但并非固定规律。

## 9. 结束验收与交付
只读核对科学结果：SCF/RELAX 物理收敛、BAND 每片+合并、W90 双 spin `All done` + hr（必要时 tb/u/wsvec/checkpoint）；sacct COMPLETED 0:0 只是第一层。记录每个数据集能使用的能窗、单位、磁性、k 网格、投影轨道、冻结窗口和实际收敛情况。保留 job manifest、源文件 hash、版本与报告；区分初筛/生产/失败/主动取消/未提交。无其他授权不得提交新任务。

## 参考（官方文档，迁移时检查本地版本）
- Slurm sinfo https://slurm.schedmd.com/sinfo.html ; scontrol https://slurm.schedmd.com/scontrol.html ; sbatch https://slurm.schedmd.com/sbatch.html ; job arrays https://slurm.schedmd.com/job_array.html ; sacct https://slurm.schedmd.com/sacct.html ; GRES https://slurm.schedmd.com/gres.html ; backfill https://slurm.schedmd.com/slurm.conf.html
- VASP GPU ports https://vasp.at/wiki/GPU_ports_of_VASP ; parallelization https://vasp.at/wiki/Optimizing_the_parallelization ; NCORE https://vasp.at/wiki/NCORE ; KPAR https://vasp.at/wiki/KPAR ; ICHARG https://vasp.at/wiki/ICHARG ; LMAXMIX https://vasp.at/wiki/LMAXMIX ; DFT band structure https://vasp.at/wiki/Band-structure_calculation_using_density-functional_theory
- Wannier90 documentation https://wannier90.readthedocs.io/
