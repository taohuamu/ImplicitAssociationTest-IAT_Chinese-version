# 内隐联想测验中文版

**简体中文** · [English](README.en.md)

![license](https://img.shields.io/badge/license-GPLv3-white)
![python](https://img.shields.io/badge/python-3.10%20~%203.12-white)
![psychopy](https://img.shields.io/badge/psychopy-2021%2B-white)
![platform](https://img.shields.io/badge/platform-Windows-white)

一个可以直接跑的中文内隐联想测验（IAT）程序，在 Ian Hussey 的开源版本基础上汉化，
并依据 **Greenwald et al. (2022)** 的最佳实践（A1–A9、B1–B12、C1–C4 及附录 A、B）进行了系统优化。

实验材料、视觉样式、指导语、按键、区块结构、计分参数全部写在一份 `config.yaml` 里，换实验材料不需要改代码。
程序按 Greenwald 等（2022）附录 A 的标准七区块排试次，按附录 B 的改进算法算 D 值（支持 D1–D6），
同时输出 C3 内部一致性信度、B9/C4 多测次重测信度、A8 逐词筛查与 C1 设备/停顿日志。
它只读写本地文件，不联网、不上传。

**[使用说明](使用说明.md)** · [设计档案](docs/design.md) · [上游版本存档](upstream/README.md)

---

## 相对上游的改动

| 项 | 上游（IAT.py） | 本版 |
|---|---|---|
| 运行环境 | Python 2 | Python 3.10 至 3.12，PsychoPy 2021 之后 |
| 中文显示 | 字体写死 Arial，中文显示为方框 | 自动选系统中文字体；目标/属性双轴配色与字形区分（A9） |
| 改实验材料 | 改 3 个 xlsx，左右位置靠约定 | 改 `config.yaml`，启动时做硬性校验与最佳实践核查 |
| 试次安排 | 固定 5 词、普通洗牌 | B3 严格交替 + B8 四试次小组独立随机化（同键连续 ≤ 4）+ B7 跨块协同等频 |
| 顺序与左右平衡 | 靠被试编号奇偶反推 | 兼容两格（`T`/`F`，平衡 B1）与四格完全平衡（`TL`/`TR`/`FL`/`FR`，正交平衡 B1 × B2） |
| 界面布局 | 类别堆叠在屏幕上方 | 默认四隅对称 `split`（目标纯白居上、属性亮黄楷体居下，无框无按键干扰）；可切 `top` |
| 计分与信度 | 需要装 R 与 RStudio | `score.py` 纯 Python：附录 B（D1–D6）、C3 三种分半信度、B9/C4 重测、A8 逐词诊断 |
| 数据列 | `accuracy` 反向编码（1 表示错） | `first_key_correct` 等自解释列，另记主试、测次、既往经验、区块停顿与设备快照（C1） |

上游的 `IAT.py`、`IAT.psyexp`、三个 xlsx 与示例图片原样未动，整体收在 [upstream/](upstream/) 目录里，
连它自己的 README 与数据脚本一并保留。它们不参与本版运行，只作对照。

---

## 实验设计与 Greenwald (2022) 对照

默认 `std7` 布局共七个区块、合计 190 试次，约需五分钟。区块 1 练目标词、区块 2 练属性词，
顺序不可颠倒（推荐 B5）；区块 3、4 为第一组联合任务，区块 5（30 试次，减小顺序效应）起目标词左右互换，区块 6、7 为第二组联合任务。

| 区块 | 左侧（T 组示例） | 右侧（T 组示例） | 试次 | 性质 | 参与计分 |
|---|---|---|---|---|---|
| 1 | 虫 | 花 | 20 | 目标词辨别 | 否 |
| 2 | 消极 | 积极 | 20 | 属性词辨别 | 否 |
| 3 | 虫 或 消极 | 花 或 积极 | 20 | 联合辨别（练习，任务 A） | 是 |
| 4 | 虫 或 消极 | 花 或 积极 | 40 | 联合辨别（正式，任务 A） | 是 |
| 5 | 花 | 虫 | 30 | 相反目标词辨别 | 否 |
| 6 | 花 或 消极 | 虫 或 积极 | 20 | 相反联合辨别（练习，任务 B） | 是 |
| 7 | 花 或 消极 | 虫 或 积极 | 40 | 相反联合辨别（正式，任务 B） | 是 |

还内置另外几种标准与扩展布局（在 `config.yaml` 的 `experiment.layout` 切换）：
- `std7_4item`（每类 4 词，184 试次：16/16/24/40/24/24/40，联合任务内各词严格等频，附录 A / B7）
- `std7_6item`（每类 6 词，192 试次：12/12/24/48/24/24/48，逐区块严格等频，附录 A / B7）
- `pilot2`（A8 刺激词预实验两区块：仅区块 1 目标词 + 区块 2 属性词，按词数 × `pilot_reps` 自动定试次）
- `nosek7`（200 试次）、`cas7`（180 试次）、`greenwald5`（140 试次）

### 关键最佳实践落实
- **B1 × B2 平衡**：支持两格编号（`T001` 任务 A 在前 / `F001` 任务 B 在前）和四格完全平衡编号（`TL001`/`TR001`/`FL001`/`FR001`，第 2 位 `L`/`R` 指定第 1 个属性所在侧）。正 D 方向永远按配置中同侧配对的语义自动对齐。
- **B3 & B8 试次随机化**：联合区块以连续 4 试次为一组独立随机化——奇数位各呈一类目标词、偶数位各呈一类属性词，严格交替且最长同键连续恒 ≤ 4。
- **B4 简短 ITI 与零闪烁**：试次间隔默认 **250 ms**（1.5 帧提前量居中对齐 VSync，启动期预热全部中文字形）；区块内类别标签持续常亮，试次结束先隐藏中央刺激再在 ITI 期间实时写盘。
- **A9 视觉区分与前端布局**：目标轴纯白无衬线（`#FFFFFF` / 微软雅黑）居屏幕上方左右两角，属性轴明亮柠檬黄加粗楷体（`#FFE047` / 楷体，黑底对比度 15.8:1，色盲友好且不与红叉撞色）居屏幕下方左右两角；同轴类别标签与中央刺激词保持同色同字体，无外框与按键文字干扰。如需传统顶部堆叠布局，将 `style.label_layout` 改为 `top`。
- **附录 A / B 错误处理**：默认七区块均为内置错误惩罚（`correct`：下方出现亮红 `X`，按对继续，反应时记到改对那一刻）；亦支持 `advance`（计算错误惩罚，配 `600` ms 或 `"2sd"`）。
- **B9 / B11 / B12 / C1 记录**：支持多测次（`--session`）、主试姓名（`--experimenter`）、既往 IAT 经验（`--prior-iat`），`.json` 自动保存操作系统、Python/PsychoPy 版本、实际分辨率、实测刷新率、解析后的字体/颜色/字号与各区块停顿时长 `block_pause_sec`。

---

## 工作原理

- **计时基准**：反应时起点取 `win.flip()` 返回的显卡翻转时刻，按键时刻取自 `event.getKeys(timeStamped=True)`，二者统一对齐到 `core.monotonicClock`；刺激出现后以约 1 kHz 轮询键盘而不做无意义的逐帧 `win.flip()`（消除 60 Hz 显示器高达 16.7 ms 的翻帧量化延迟），刺激上屏前的误触按键全部丢弃。
- **启动即校验**：`validate()` 拦截配置错误（包括跨类别重词、非法占位符、无效颜色等）；`--check-only` 另输出 A3/A5/A9/B3–B8 最佳实践自检清单。
- **逐条落盘与窗口保护**：每完成一个试次即写入并刷新缓冲区，中途按 Esc 或遇异常均安全关闭全屏窗口并保存已完成数据与中止状态快照。

---

## 四个脚本

| 脚本 | 作用 | 何时用 |
|---|---|---|
| `check.cmd` | 校验配置、打印区块安排与 Greenwald (2022) 最佳实践自检，不弹窗 | 每次改完配置 |
| `run.cmd` | 正式施测，弹出编号/测次/主试/既往经验录入框 | 每次施测 |
| `score.cmd` | 扫描 `data/` 目录计分，输出 D 值、分半信度与逐词诊断 | 收完数据 |
| `edit.cmd` | 用记事本打开 `config.yaml` | 改材料时 |

---

## 安装

前置要求：Windows 10 以上，Python 3.10 至 3.12。

```bash
pip install psychopy pyyaml
```

装好后双击 `check.cmd`，看到「自检通过」即可开始。启动脚本会依次自动查找便携 Python、PsychoPy 独立版与系统 `PATH` 中的 `python`。

---

## 换实验材料

打开 `config.yaml`，修改 `concepts` 与 `attributes` 里的 `name` 和 `exemplars`，保存后跑一次 `check.cmd`。
指导语使用 `{L}` `{R}` `{KEY_L}` `{KEY_R}` `{ERROR_RULE}` `{COMMON}` 占位符自动生成，换词表、换按键或切换错误处理模式均无需手动改指导语。

---

## 计分与心理测量诊断

```bash
python score.py                          # 扫描 data/ 目录并输出全套报告
python score.py data/T001_xxx.csv        # 只算单个文件
python score.py --delete-below-400       # D2 / D5 / D6 变体（删除 <400ms 试次）
python score.py --penalty 2sd            # advance 模式使用 2×SD 惩罚（D3 / D5）
python score.py --error-rate-exclude 0.2 # 可选启用错误率剔除线（默认按 C2 关闭）
python score.py --config custom.yaml     # 从指定配置文件读取计分参数
```

严格按 **Greenwald et al. (2022) Appendix B** 十步法实现：
1. 仅用联合区块（3、4、6、7），按区块序号配对 `(A1, B1)` 与 `(A2, B2)`；
2. 剔除超时及 `RT > 10,000 ms` 试次；剩余试次中 `< 300 ms` 超过 10% 则剔除该被试；
3. 按 C2 默认不按错误率剔除（错误率 > 30% 时在 `note` 标注提醒，便于稳健性检验）；
4. 内置惩罚模式直接用改对后反应时（D1/D2）；`advance` 模式替换为 `区块正确均值 + 600ms`（D4/D6）或 `区块正确均值 + 2×区块正确SD`（D3/D5）；
5. 分别用 A1&B1、A2&B2 **全部剩余计分试次**算两个包容性标准差（inclusive SD），两段标准化差值取平均即为最终 D 值。

默认输出到 `data/` 目录：
- `processed.csv` — 每被试/测次一行，含 `D1`、`D1a`/`D1b`、C3 分半子分（`D_split1`/`D_split2`、`D_odd`/`D_even`）、`D_variant`、`D_1998_log`、正确率、快速试次比例与剔除原因；
- `item_stats.csv` — 逐刺激词错误率、均值/中位数 RT 与 **A8 达标标记**（区块 1&2 错误率 ≥ 10% 或均值 RT > 800 ms 预警）；
- `block_stats.csv` — 逐区块错误率与平均/中位数 RT；
- `participant_averaged.csv` — 存在多测次时生成每人均值 D（B9）；
- `report.txt` — C1–C4 汇总报告，含 **C3 三种分半信度**（方案 5 四类别×时间均衡 ABBA 分半、方案 1、方案 2，报告原始 $r$ 与 Spearman-Brown 校正，多测次样本自动按独立被试首测计算）、**C4 重测信度**及 B1/B2/B11 分组均值。

---

## 开发与测试

```bash
python tests/test_core.py        # 布局、B1–B8、A9 样式、跨序配对与黄金计分用例
python tests/test_regression.py  # 边界条件、等长区块配对、D3/D4、C2/C3/C4 与 A8 诊断
python run.py --check-only       # 校验配置与最佳实践自检，不弹窗
```

两套测试均不依赖 PsychoPy，可在任何装有 `pyyaml` 的 Python 3 环境中运行。

---

## 目录

```text
├─ run.py                    施测主程序
├─ score.py                  计分与心理测量诊断
├─ config.yaml               全部实验内容与视觉/计分配置
├─ check.cmd                 校验入口
├─ run.cmd                   施测入口
├─ score.cmd                 计分入口
├─ edit.cmd                  编辑配置
├─ data/                     被试数据与统计输出（不入版本库）
├─ tests/test_core.py        核心单元测试（不依赖 PsychoPy）
├─ tests/test_regression.py  回归与信度/诊断测试
├─ docs/design.md            实现细节与设计取舍
├─ 使用说明.md               施测现场手册
├─ upstream/                 上游版本原样存档，不参与运行
├─ LICENSE                   GPLv3
├─ .gitattributes            换行符规则
└─ .gitignore                数据与缓存排除规则
```

---

## 不要做的事

- **不要把被试数据提交到仓库。** `.gitignore` 已排除 `data/` 下的 csv、json 与 txt，切勿手动强制提交。
- **不要用 Excel 或 WPS 直接保存原始 csv。** 清洗数据请用脚本另存，避免破坏编码与格式。
- **不要在施测途中改 `config.yaml`。** 程序只在启动时读一次配置，中途修改会让 json 快照失真。
- **不要在指导语里手写「按错会怎样」。** 保留 `{ERROR_RULE}` 占位符由程序自动填充，确保与实际行为一致。

---

## 参考文献

- Greenwald, A. G., Brendl, C. M., Cai, H., et al. (2022). Best research practices for using the
  Implicit Association Test. *Behavior Research Methods, 54*(3), 1161–1180.
  https://doi.org/10.3758/s13428-021-01624-3
- Greenwald, A. G., Nosek, B. A., & Banaji, M. R. (2003). Understanding and using the implicit
  association test: I. An improved scoring algorithm. *Journal of Personality and Social Psychology, 85*(2), 197–216.
- Greenwald, A. G., McGhee, D. E., & Schwartz, J. L. K. (1998). Measuring individual differences in
  implicit cognition: The implicit association test. *Journal of Personality and Social Psychology, 74*(6), 1464–1480.
- Nosek, B. A., Greenwald, A. G., & Banaji, M. R. (2007). The Implicit Association Test at age 7:
  A methodological and conceptual review. In J. A. Bargh (Ed.), *Social psychology and the unconscious*
  (pp. 265–292). Psychology Press.
- 施媛媛, 蔡华俭. (2016). 简式内隐联系测验原理及最新研究进展. 中国科学院心理研究所.

## 声明

本仓库在 [ianhussey/IAT](https://github.com/ianhussey/IAT)（Ian Hussey, 2016）的基础上汉化并适配，
上游文件原样保留。实验范式源自 Greenwald, McGhee 与 Schwartz（1998），
计分遵循 Greenwald, Nosek 与 Banaji（2003），施测与报告细节依 Greenwald 等（2022）的最佳实践。

## License

[GPLv3](LICENSE)
