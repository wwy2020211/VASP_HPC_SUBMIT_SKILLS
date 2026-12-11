---
name: hpc-vasp-slurm-workflow
description: Inspect Slurm resources and minimize queue-to-result time for VASP SCF, relaxation, fixed-density BAND and Wannier90 workflows; choose CPU/GPU, validate compatibility, submit independent shards and dependencies, recover safely. Use for new clusters, P100/V100/V100S/A100/H200, queue analysis, memory failures and band merging. Never change unrelated jobs.
---
# HPC / VASP / Wannier90 资源调度 Skill

目标：最小化**从提交到可用结果的总时间**，而不是单次计算时间或GPU数量。保持物理模型不变；避免无意义的排队、重算和资源占用。适用 Slurm 集群；其他调度器须先重写适配层。

## 执行规则
1. 先确认项目根目录、科学任务、目标精度、已完成文件、用户授权范围。只读检查先行；不自动取消、修改或提交任务。禁止用用户名批量取消；其他项目（本案例 H200 弛豫）保持原样。
2. 用 `scripts/probe.sh [partition] [node]` 采集资源、队列、优先级、权限和历史；详见 `references/operations.md`。不要把 Berlin 分区/路径/GRES 名称带到其他集群。
3. 分类任务：SCF/RELAX 可用 GPU 或 CPU；固定密度 DFT BAND 可按 k 点分片；Wannier 接口通常优先经过验证的 CPU 版；独立 spin 的 Wannier90 单核优先；MERGE/分析用小 CPU。HSE、SOC、DFPT、特殊功能先确认独立性与编译支持。
4. 选择资源：以实际可调度 CPU、内存、GRES、账户与 QOS 为准；同时考虑 GPU 节点的闲置 CPU（须允许 CPU-only）。不申请未使用的 GPU；不要把主机 RAM 当成显存。先做短小真实 pilot，确定二进制、MPI、GPU 架构、峰值内存、耗时和输出精度；`--test-only` 不是承诺。
5. 提交前：冻结 POSCAR/POTCAR/INCAR/KPOINTS、程序版本、源 CHGCAR/WAVECAR，记录路径、校验和、参数、JobID；核实目录、依赖、磁盘及配额。先预检，再用明确的配置提交。CPU/GPU/串行 Wannier 模板见 `scripts/run-stage.sh`。
6. 对已收敛 SCF 的普通共线半局域 DFT(+U)固定势 BAND，使用 `scripts/band.py prepare` / `scripts/run-band-array.sh` / `scripts/band.py merge`。将独立 k 点保留原始次序、重复端点与两自旋；不得分割 SCF 或直接拼接 MMN。完整例子见 operations。
7. 优先 DAG `SCF → BAND数组 → MERGE` 和 `SCF → INTERFACE → DP/EG(spin1,spin2)`；只有确有数据依赖才串联。用 afterok，且脚本必须验证科学成功才返回0。并发度由配额、内存、I/O、等待时间决定，不能一律 `%1` 或无限制。
8. 故障排查先定位作业步骤、日志及输入；CPU OOM、GPU OOM、ABI/cc70、电子不收敛、工作目录错、依赖失效分别处理。只重算失败阶段或分片，不覆盖已验证输出。
9. 成功验收：Slurm COMPLETED 0:0 + 计算程序正常结束 + 物理收敛/维度/输出完整 + 来源一致。初筛 DIS10、达到迭代上限、非自洽分片 occupation 均不得当作最终收敛证据。
10. 最终输出：资源方案表（候选分区/卡型/CPU/RAM/显存/预计队列+计算时间及证据）、命令、job manifest、验收结果、未确认事项及恢复方案。若只有用户粘贴日志，明确不能实时登陆或验证集群。

## 新集群最少需要的信息
`hostname; sinfo; scontrol show partition; scontrol show node; squeue; sshare; sacctmgr show assoc`；GPU 型号与显存、CUDA/NVHPC/MPI、CPU/GPU VASP 路径和 Wannier90 版本；当前账户/QOS、允许 CPU-only 的分区、工作目录与配额。配置从 `scripts/cluster.env.example` 复制为自己的文件，不直接运行示例。

## 附件导航
- `references/operations.md`：完整操作手册、资源选择、命令、故障树与实测数据。
- `references/berlin-case.md`：本轮历史证据、成功策略与不可移植的本地配置。
- `scripts/probe.sh`：只读资源快照。
- `scripts/run-stage.sh`：显式环境/工作目录 CPU、GPU、Wannier 启动器（需 pilot）。
- `scripts/band.py`：独立 k 点分片/严格读取/重复点和目标能窗验收；共线 ISPIN=2 专用。
- `scripts/run-band-array.sh`：单 GPU、每 array task 顺序运行若干分片；失败不生成成功标记。
- `scripts/cluster.env.example`：站点配置示例。

## 不可越过的边界
不为缩短排队而未经授权降低 ENCUT、NBANDS、k 网格、收敛标准或改变 U/磁性/赝势；性能参数改变导致实际 NBANDS 或结果改变也须检查。不能通过绕过账户、QOS、GRES、cgroup 或共享政策获得资源。无正式分配不得直接占用 GPU/计算节点。登录节点仅做轻量查询和准备；大型校验、合并和矩阵处理在作业内运行。

## 本地验证边界
`python3 scripts/test-band.py` 是无集群的合成数据测试，覆盖 180→12×15、全带阈值拒绝、目标带通过、目标带错误拒绝、截断和 CHGCAR 变化拒绝。Shell 模板通过 `bash -n`；没有实际登录任何集群或运行 VASP，所有真实提交都必须 pilot。本包不是自动安装到 ChatGPT 的插件；可作为后续对话的参考 Skill 或移植到支持 SKILL.md 的执行环境。
