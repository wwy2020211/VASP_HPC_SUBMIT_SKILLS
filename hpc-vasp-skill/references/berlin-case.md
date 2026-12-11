# TU Berlin 实测案例（2026-12-10 至 11）

以下来自本轮用户提供的历史脚本和终端记录；不是当前实时可用资源，也不是其他集群配置。实际可用性、权限、计费、版本与性能必须重新验证。

## 资源快照
- P100：GRES `gpu:tesla`，feature `tesla_p100`。gpu001/002/003 历史 idle、40 CPU、515000 MiB 配置 RAM；gpu021 40 CPU、257000 MiB；另有 mix 节点 gpu005 等。gpu_short 历史24h，gpu 7d，standard 14d；CPU-only 实际成功。无需申请 P100 卡即可使用 GPU 节点空闲 CPU（按本站规则）。
- V100S：GRES `gpu:v100s`，feature `tesla_v100s`，16 CPU/节点、385540 MiB RAM，历史 32GB GPU。gpu048–052 各1卡；gpu053/054/058/059/060 各2卡，共15张。部分属于 scioi_gpu，部分 ex_scioi_gpu。曾出现分区 AllowAccounts 与实际可运行行为看似不一致；用户当时实际 pilot/job 成功，不能据此推断其他账号/现在也有权访问。遵守管理员授权。
- 原始测试曾排除 gpu022,023,024,026,027，因不想让本任务与其他 GPU 项目争资源；不是通用规则。H200 排队是另外项目，不动。
- 当时 `--test-only` 曾预报约72小时，实际任务很快启动；仅作参考。历史 fair-share/age/job-size 权重不同，不能移植。

## 本地二进制（历史路径，仅供同一集群核对）
CPU VASP+Wannier：`/beegfs/scratch/weiya/software/2026_07_Source_Code/vasp.6.6.1_w90/bin/vasp_std`，OpenMPI 5.0.10，UCX 1.20.0，FFTW 用户目录。Wannier90：`/beegfs/scratch/weiya/software/wannier90-3.1.0/wannier90.x`，当时 serial build。常规 GPU cc70：`/beegfs/scratch/weiya/vasp_gpu_cc70/bin/vasp_std_gpu`，同目录树 `env_vasp_gpu.sh`（实际位置复查）。旧 GPU+W90 build 缺 cc70 对应 device symbol，V100S A2 接口 job 2190878 约11s失败，不等于普通 cc70 GPU build 无法跑 BAND。实际成功 GPU wrapper 用 `mpirun --bind-to none -np "$NR" "$VASP"`、OMP=1、NCORE=1；这属于本地 ABI/绑定经验。

## 案例结果表
|计算|关键配置/结果|实测|
|---|---|---|
|EDP 原 BAND|180k、384bands、2 P100、KPAR2、GPU OOM|约2m17–21s 后失败，host MaxRSS约105–106GiB；GPU OOM 不是主机内存不足|
|EDP 改 V100S|12×15，6数组元素×两片，每任务1 V100S、1MPI、4 CPU申请、200G RAM申请|每元素约15–16min；三个系统全部完成|
|P21N80/81 BAND|同样12×15、V100S|每元素约17–33min；12/12数组元素成功，merge 1–2s|
|EDP merge|最初全384带误差阈值0.05eV失败|目标113–336带重复点差约0–1µeV；EF±5eV约≤4µeV；所有重复组合的最高带误差最高约0.245eV（P），保留并警告，不宣称高带收敛|
|MASTER/A2 原接口|曾 CPU OOM，拆为 SCF + interface|MASTER SCF 2h13m、interface4h40m；A2 SCF7h21m、interface7h40m|
|A/B DIS10|9模型18个单核任务，复用 MASTER 接口|约7–17min/任务；成功退出不等于解纠缠收敛|
|A2 DP224 最终|128k、双 spin，单核12G每任务|10m03s/10m07s；W90 主阶段约7.8s，输出/plot约500s；每 spin hr539M、tb1.7G、wsvec518M、chk687M、u190M|
|P21N80/81 SCF|16k、384bands、PBE+U2|10h24m/10h56m，不应套用早先1–2h估计|
|P21N DP/EG|224/32轨道，双 spin|8个 W90 均 All done；DP各84M hr，EG各1.8M hr|
|SNO161|NELECT1249、768bands，SCF 19 k（实际不可约）；BAND 16+16+16+16+8|SCF 2h15m44s；前4片约30min/片，末片15m32s；全部成功，未发现 W90 输出|

EDP 的最高空带误差来自何种机制未严格证实；高未占据带不充分收敛是合理假设，需独立增 NBANDS/改收敛测试证实。验收策略不是简单放宽全带阈值，而是明确目标范围、记录所有偏差与适用范围。P21N 低能比较需其自身验证，不能直接复制 EDP 误差数值。

## 关键恢复经验
1. 原 CPU SCF+接口内存失败，拆为 SCF 与专用接口两阶段，在足够主机 RAM 的 CPU 节点完成；避免重新算已收敛 SCF。接口的资源申请应基于本体系矩阵和历史峰值，不盲缩。
2. BAND 计算时共用同一收敛 CHGCAR，显式 k 点，分片保留路径端点；解除不必要的 `%1` 并发限制。替换原 BAND 后，P21N 的 interface 先 hold 再安全重新绑定依赖，并保留其他项目任务。
3. A2 PREP 2192939 失败不是 VASP 失败；脚本 cwd 为 wannier_test 根目录，grep OUTCAR 失败。其接口已生成两自旋 AMN/MMN/EIG。独立 w90_final 目录，软链接大文件，复制 `.win`，complete_win.py 按 POSCAR/KPOINTS/IBZKPT 补全4块，检查 AMN 224×128×224，MMN 224×128×6，num_iter0，两个新单核任务 2193580/2193581 成功。
4. A1 最大局域化约282s/步，16h多约206步；A6未跑。最大局域化与解纠缠不同，不能为更小 spread 盲目长跑。固定 A5 子空间下 gauge-dependent spread 仅约1.18%（spin1）理论可减上限；A6若继续解纠缠则 ΩI 也可能变化。此物理判断不等于资源调度通用规则。

## 原始资料定位（来自本轮对话上传文件，不随 Skill 分发）
- `Pasted markdown(20261211-011630).md`：P100 sinfo、test-only；`Pasted markdown(20261211-051804).md`：分区、fair-share、调度器配置。
- `Pasted markdown(6).md`、`Pasted markdown(7).md`：V100S 节点、GRES；`Pasted markdown(8).md`：cc70 device symbol 报错。
- `Pasted markdown(20261211-045254).md`：GPU OOM；`Pasted markdown(20261211-053610).md`：实际 GPU wrapper。
- `submit_EDP_P21N_V100S.sh`：原始 12×15 分片、数组、合并、依赖重接脚本（原始文件的全带严格阈值和 `%1` 已在集群后续修复，不能把它当最终模板）。`submit_P21N_PBEU2.sh`：原始 SCF/BAND/interface/DP/EG 工作流。
- `Pasted markdown(20261210-202604).md`：原始 W90 作业脚本与 complete_win；`Pasted markdown(20261211-164812).md`：A/B/C W90 结果；`Pasted markdown(20261211-165559).md`：A2最终成功及161原子 SCF/BAND 验收。
- 部分 EDP/P21N job accounting、merge patch 与 throttle 调整来自用户直接粘贴的对话终端输出；不是从原始上传脚本推断已修复。
