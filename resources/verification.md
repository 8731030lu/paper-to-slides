# 构建后核验（verification）与渲染记录

`pptx_verify.py` 做机械检查与导出渲染。人工（Agent）复核语义层。

## 自动检查（python pptx_verify.py --deck work/deck.pptx --plan work/plan.json --work work/ --out work/verify/）
- 文件可打开、页数 ≤ slide_limit、页数与 plan 一致。
- 每张图/表：figures.json 有记录、图片文件存在、题注前 60 字符能在 paper.txt 找到。
- 每个 point 中的数字能在 paper.txt 找到（找不到只告警——可能来自图内文字，需人工确认）。
- **行号溯源**：找到的数字与题注记录命中行（P页:L行）→ work/verify/provenance.json，
  证据映射时并入 evidence_map。
- 每页（除 title）有备注，且 ≥30 词或 ≥60 字符（30–60 秒口语稿量级）；不足告警。
- 溢出审计（字体度量，CJK 逐字断行）；字体可用性；CJK 文本页额外检查
  `fc-list :lang=zh` 是否有中文字体（无则豆腐块风险告警）。
- 渲染：soffice → PDF → pdftoppm 生成 PNG 预览；Windows 无 soffice 时用 PowerPoint COM。
  输出 work/verify/render_record.json（含 cjk_font_families 与 has_cjk_slides）。

## 视觉复核（Agent 必做，2–4 张关键预览）
1. 标题页：标题/副标题完整，无溢出。
2. 图最密的页：裁剪无错位/缺角/截断，题注在图下方且完整。
3. 数据表页：表格图清晰可读，数字与要点一致。
4. 结论页：要点完整、无豆腐块（√、ᵀ、ϵ 等特殊字符在平台字体下是否正常）。
发现问题 → PROMPT_FIX 改 plan.json → 重跑 build/verify，最多 2 轮；
未解决项写进 uncertainty.json。

## 导出与换机打开
- 交付 deck.pptx（源文件，可逐页编辑）与 deck.pdf（放映/复核用）。
- render_record 记录渲染工具、版本、字体清单与可用性；字体缺失时如实记录替换。
- 复核人步骤：打开 deck.pptx 逐页检查 → 打开 PDF 对照 → 用 plan.json/evidence_map.json
  逐页回溯论文页码与图/表编号。

## 语义复核清单（Agent 执行，逐页）
1. 本页 claim 是否来自 spine 的主结论（不是摘要段落搬运）？
2. 每个 point 的数字/单位/方法与 paper.txt 原文一致？
3. 图编号与页内容对得上（张冠李戴检查）；schematic 是否已标注？
4. outline 页与最终页集逐项一致？
5. 备注是否与页面文字不重复且含过渡与 Q&A 备援？
6. 页脚/配色是否来自模板，未覆盖母版样式？
任一项不符：修改 plan.json 后重跑 build/verify，改动记入 CHANGE_LOG.md。

## 阻断 vs 告警
- 阻断（退出码 2）：页数超限、deck 打不开、图文件缺失、版式不存在。必须先修再交付。
- 告警：溢出已由自动收缩解决、数字未在文本层找到（图内数字）、字体替换、无渲染器。
  告警允许交付，但必须写进 result.json 的 uncertainty/change_log。
