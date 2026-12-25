---
name: paper-to-slides
description: 把科研论文转成可讲解、证据可回溯、可编辑的学术 PPT（PPTX）。当任务输入包含论文 PDF、PPTX 模板与汇报约束（听众/时长/页数），或用户要求“论文转 PPT / 学术汇报 / slides from paper / deck from paper”时使用。流程：PDF 页级提取与图/表定位 → 论文主线（问题-方法-证据-结论-限制）→ 页级主张与讲解备注 → 按模板占位符生成可编辑 deck → 溢出自检与 PDF/PNG 渲染 → result.json 证据映射交付。中文/英文论文均支持。
---

# paper-to-slides：证据锚定式论文转学术 PPT

**这条 Skill 解决什么**：把连续叙述的论文结构重写为页级主张的学术汇报——
每页一个主张，主张挂在论文的真实图/表/章节上；成品严格套用给定模板的
母版/版式/主题配色，打开即可放映、可逐页编辑、可导出 PDF/PNG 复核。
**不是**把摘要和段落切块贴进页面。

## 适用条件与触发
- 输入：`/input/case.json`（含 case_id、论文/模板路径、听众/时长/页数约束、
  output_contract 字段）、论文 PDF、PPTX 模板（可能带起始 deck）。
- 触发：任务要求把论文/研究材料做成汇报 PPT（中英文均可）。
- 环境：Linux 运行时；预装 pdftotext/pdftoppm（pdf-text/render-tool）、
  soffice（office-renderer）、Python。缺失依赖按 resources/failure-handling.md 处置。

## 关键约定（先读这些文件再动手）
- `SKILL_DIR` = 本 SKILL.md 所在目录（评测机上为 /skills/weekly-skill）。
  所有脚本在 `$SKILL_DIR/scripts/`。
- 工作区 `/app/work`，最终交付 `/app/output`。
- 材料路径以 case.json 为准；相对路径先按 case.json 所在目录解析，
  找不到再在 /input/ 下找。
- 全程红线：**不补造论文没有的数字/图/结论；数字与单位逐字搬运；示意图标注
  [schematic] 不得当数据展示；他人结果不写成本文结果。**
- 模型预算：总请求 ≤ 20 次（约 64 上限的 1/3），单次输出 ≤ 16K tokens。
  脚本做确定性工作，模型只做理解、改写与渲染图的视觉复核。
- 增量落盘：每完成一个阶段就把已定型产物复制到 /app/output（保住成果，
  防 900 秒超时丢全部产出），最后一步再统一组装 result.json。

## 流程（按序执行，每步产物都落盘，任何一步失败按 resources/failure-handling.md 降级交付）

### 0. 读契约（1 次请求）
读 `/input/case.json` 与任务说明。确定：case_id、论文路径、模板路径、
听众/时长/页数上限、output_contract 字段、语言。写 `work/case_summary.json`：
`{"case_id","paper","template","audience","time_minutes","slide_limit","language","output_contract"}`。
没有 output_contract 时记为 null（make_result.py 会兜底）。

### 1. PDF 页级提取与图/表定位（脚本，0 次请求）
```bash
python "$SKILL_DIR/scripts/pdf_pages.py" "<paper.pdf>" -o work/paper
```
产出：paper.txt、pages/pageNNN.txt、pages/pageNNN.png、captions.json（检测到的
图/表题注）、figures.json（每图裁剪记录：confidence、ink_fraction、
caption_verbatim、file）、meta.json（工具版本与告警；`ocr_used` 标记 OCR 兜底）。
无文本层（扫描件/加密）时脚本自动用 tesseract（eng/chi_sim）重建文本层与词框，
题注锚定与裁剪照常工作；OCR 失败才按 resources/failure-handling.md 降级。

### 2. 主线提取（2–4 次请求）
按 resources/spine-method.md 分块读页（每块 ≤ 5 页），用
resources/prompts.md 的 PROMPT_SPINE_CHUNK 逐块提取，汇总写 `work/spine.json`。
用 captions.json 校验每个引用编号真实存在。角色（schematic/data）由题注与上下文判断。

### 3. 模板盘点（脚本，0 次请求）
```bash
python "$SKILL_DIR/scripts/pptx_inspect.py" "<template.pptx>" -o work/template.json
```
按 resources/template-method.md 读 template.json（母版、版式、占位符、主题色/字体、起始页）。

### 4. 页级计划 plan.json（1–2 次请求）
按 resources/page-grammar.md 用 PROMPT_PLAN 生成 `work/plan.json`，
逐字段符合 `$SKILL_DIR/resources/plan-schema.json`。页数 ≤ slide_limit；
layout 映射依据 template.json；figures 只引用 figures.json 中真实存在的记录；
meta.theme_fonts 从 template.json theme 抄入；meta.footer 写短标签。
备注（notes）按 resources/notes-method.md 与页面文字分开写：每页 30–60 秒
口语化讲解（≥30 词或 ≥60 字符），核验脚本会检查。

**claim 支撑检查（脚本，0–1 次请求）**：写完后立即跑
```bash
python "$SKILL_DIR/scripts/claim_check.py" --plan work/plan.json \
    --paper work/paper.txt [--pages work/paper/pages] --out work/claim_check.json
```
脚本对每页 claim/title/point 的内容词在其所引论文页文本中做覆盖度核对，
覆盖率 < 0.5（即写法在所引页面找不到依据）即告警。有告警必须用 PROMPT_FIX
修正该条主张或其引用页码后重跑（1 次请求）；标题类告警可忽略。改写允许改写措辞，
但内容词与数字必须能在所引页面找到依据——这防止把他人结果写成自己结果、
防止引用页码错误，也防止编造结论。claim_check.json 是交付要件（缺了会被
fail-closed 降级）。每步完成后把耗时写一行进 work/timings.json
（step/seconds/notes），用于效率证据。

### 5. 构建 deck（脚本，0 次请求）
```bash
python "$SKILL_DIR/scripts/pptx_build.py" --template "<template.pptx>" \
    --plan work/plan.json --work work/ --deck work/deck.pptx
mkdir -p /app/output
cp work/deck.pptx /app/output/deck.pptx   # 立即落盘，保住成果
```
脚本自动：选版式/复用起始页、填占位符、字号自动收缩（标题 ≥ 22pt、正文 ≥ 14pt、
题注 ≥ 9pt）、溢出时删最低优先级 point（记录 CHANGE_LOG.md）、配图+题注、页脚、备注。
CJK 文本逐字断行（拉丁串按词），保证中文页面的度量与换行正确。
产出 work/build_report.json。模板缺失时用内置默认版式（记录 CHANGE_LOG）。

### 6. 核验、视觉复核与渲染（脚本 + 1–3 次请求）
```bash
python "$SKILL_DIR/scripts/pptx_verify.py" --deck work/deck.pptx \
    --plan work/plan.json --work work/ --out work/verify/
cp work/verify/deck.pdf /app/output/deck.pdf 2>/dev/null || true
cp work/verify/slide-*.png work/verify/preview_all* /app/output/previews/ 2>/dev/null || true
```
检查：可打开、页数 ≤ 上限、图文件存在、题注/数字能在 paper.txt 找到并记录
命中行号（work/verify/provenance.json，P页:L行）、逐框溢出审计、字体可用性、
CJK 字体（fc-list :lang=zh，防豆腐块）、危险 Unicode 符号（防数学符号变豆腐块）、
备注存在与时长、图引用↔提取记录一致性（防张冠李戴）、schematic 标注双向启发式
（防示意图当数据）、表格裁剪件 OCR 数字与论文文本一致性（防裁剪错位）；
导出 deck.pdf 与 PNG 预览。
阻断项（exit 2）必须先修。有告警时用 PROMPT_FIX 改 plan.json（1 次请求）后重跑 5–6；
**表格裁剪件 OCR 数字告警除外**——那类告警的处置是视觉复核该表裁剪图
（确认裁剪正确即可，通常无需改 plan）。

**视觉复核（必须做）**：用读图工具查看 2–4 张关键预览（标题页、图最密的页、
数据表页、结论页），逐项核对：图裁剪无错位/缺角、无真溢出、无乱码/豆腐块、
题注在图下。发现问题用 PROMPT_FIX 改 plan.json 并重跑 5–6，最多 2 轮；
仍无法解决的问题如实写入 work/uncertainty.json。

### 7. 证据映射与交付（脚本，0–1 次请求）
- 由脚本确定性生成 `work/evidence_map.json`（符合
  `$SKILL_DIR/resources/evidence-schema.json`）：plan.json + verify/provenance.json
  + figures.json 三合一，**P页:L行 命中自动并入每页/要点/图的来源**，无需模型撰写：
```bash
python "$SKILL_DIR/scripts/make_evidence.py" --plan work/plan.json \
    --provenance work/verify/provenance.json --out work/evidence_map.json
```
- 写 `work/status.json`（complete/partial/failed + notes）、
  `work/uncertainty.json`、`work/contract_values.json`（output_contract 各字段 → 产物路径/内容）。
- 组装并部署（make_result.py 会 fail-closed：缺 evidence_map/provenance/
  verify_report/deck 时自动把状态降为 partial 并写入 uncertainty，防止谎报 complete）：
```bash
mkdir -p /app/output/previews
python "$SKILL_DIR/scripts/make_result.py" --case /input/case.json \
    --work /app/work --out /app/output/result.json --output-dir /app/output
cp work/deck.pptx /app/output/deck.pptx
cp work/verify/deck.pdf /app/output/deck.pdf 2>/dev/null || true
cp work/verify/slide-*.png /app/output/previews/ 2>/dev/null || true
cp work/verify/preview_all* /app/output/previews/ 2>/dev/null || true
cp work/plan.json work/evidence_map.json work/spine.json /app/output/ 2>/dev/null || true
cp work/verify/verify_report.json work/verify/render_record.json work/verify/provenance.json \
   work/CHANGE_LOG.md /app/output/ 2>/dev/null || true
```

## 输出目录 /app/output 结构
```
result.json          # 回显 output_contract 全部字段 + case_id + status/来源/不确定性/变更记录/文件清单
deck.pptx            # 可编辑源文件（母版/版式/主题未动）
deck.pdf             # 渲染导出（有渲染器时）
previews/slide-*.png # 逐页预览
plan.json            # 页级计划（金标准：页序/主张/图引用/备注）
evidence_map.json    # 页级证据映射（可回溯到论文页码与图/表编号）
spine.json           # 论文主线
verify_report.json   # 核验报告（页数/溢出/字体/数字逐字检查）
provenance.json      # 每个数字/题注在论文中的 P页:L行 命中记录
render_record.json   # 渲染工具/版本/字体（含 CJK 字体族）记录
CHANGE_LOG.md        # 自动收缩、删点、替代版式等一切改动
```

## 资源与脚本索引
- `resources/spine-method.md` 主线提取方法与红线
- `resources/page-grammar.md` 页级语法与密度规则
- `resources/notes-method.md` 讲解备注写法
- `resources/template-method.md` 模板盘点与版式纪律
- `resources/verification.md` 核验清单（阻断 vs 告警）
- `resources/failure-handling.md` 异常处置表
- `resources/benchmark.md` 本地对照基准（无 Skill 代理基线 vs 本 Skill）
- `resources/prompts.md` 四个提示词模板
- `resources/plan-schema.json` / `evidence-schema.json` / `result-schema.json` 数据契约
- `scripts/pdf_pages.py` PDF 页级提取 + 图/表裁剪
- `scripts/pptx_inspect.py` 模板盘点
- `scripts/pptx_build.py` 按模板构建 deck
- `scripts/claim_check.py` claim 支撑检查（主张可回溯到所引论文页）
- `scripts/pptx_verify.py` 核验 + 渲染导出
- `scripts/make_evidence.py` 证据映射（plan + provenance + figures 脚本化生成）
- `scripts/make_result.py` result.json 组装（fail-closed 交付检查）
- `scripts/text_metrics.py` 字体度量（build/verify 共用）

## 依赖与安装
Python 3.8+；`pip install python-pptx pillow`（build 前检查，缺则安装；
装不上走 failure-handling.md）。pdftotext/pdftoppm、soffice 由运行时提供。
