# 黄金讲义参照库（`references/` · 两层切分 + S1–S4 语义切片）

> **核心原则**：**能交给编译与测试工具确定性把关的（版式、MathML、跨屏溢出、覆盖表、数学正确性），绝不浪费上下文靠读旧讲义临摹；模型上下文 100% 留给工具测不出来的 S1–S4 语义与理解性切片（总计 ~6,000 字）**。

## 一、两层职责边界

| 层面 | 把关手段 | Agent 写作时的正确心态 |
|---|---|---|
| **工具直接编测层** | `build_hybrid.py`（壳子 + 4 重 MathML 净化）+ `audit_lecture.py --browser`（6 项 MathML 红线 + 四视口 0 溢出 + 行号反查 + 基线画像）+ SymPy 独立验算 | **零临摹负担**：只管按最简 Markdown 语法写好内容，格式/渲染/溢出/算术全由工具确定性兜底 |
| **语义理解参考层（S1–S4）** | `lecture.py ref --domain <域>` 按学科下发 ~6,000 字高纯度切片与 `what_to_emulate` 看点注解 | **必须完整精读**：迁移主线张力、动机先行节奏、直觉翻译、零跳步展开与排雷深度 |

## 二、S1–S4 四个语义切片（总计 ~6,000 字甜点）

| 切片 | 读什么（本仓优先，跨机回退 Skill 内置） | 必须迁走的语义看点 |
|---|---|---|
| **S1 · 宏观主线与标题（~1.5k 字）** | 篇首 + 学习路线 + 全书 `h2/h3` 目录骨架（`--extract-s1-toc` 自动抽）+ 6 组好坏标题对照 | 主线叙事、教材严谨骨架×主线推进标题、Unit 0 全局地图 |
| **S2 · 同领域黄金单节（~3k 字）** | `math`: `06-pde` 6.1–6.2 / `physics`: `03-physics` 10.1 / `prob`: `02-probability` 6.3 / `research`: `08-pcb-sim` Unit 1 | 动机先行、例题拉出理论、物理/几何直觉翻译、关键步展开与折叠详略平衡 |
| **S3 · 讲法微操正反对照（~1.5k 字）** | Skill `exemplars/L3-pedagogy-contrasts.md`（6 组晦涩 ❌ vs 一读就懂 ✅ + 读者三问） | 杜绝符号空降、把“注意计算”升级为边界反转/判别口诀 |
| **S4 · 本课 Unit 1 活体锚点** | 本课过门禁的 Unit 1 源稿（写 Unit 2–N 或派子代理时通过 `--unit1` 自动注入） | 锁定全书跨章记号水位、例题拆步粒度与主线回扣话术 |

## 三、开工一键命令

```bash
# 拉取本学科 S1–S4 精准路径、精读看点与工具托底声明（可加 --extract-s1-toc 自动抽旧课目录树）
python3 pipeline/scripts/lecture.py ref --domain math --extract-s1-toc

# 派发子代理写 Unit 2–N 时，一键生成可直接贴进 Prompt 的同源参考锚定块（含 S4 Unit 1）
python3 pipeline/scripts/lecture.py ref --domain math --unit1 content/lectures/<NN-课名>/<简称>正文1.md --print-subagent-brief
```

> **切勿误读**：`content/lectures/06-pde-v3/` 与 `pipeline/configs/偏微v3-*.json` 是早期手写 HTML 实验归档，已淘汰，**禁止参考**。
