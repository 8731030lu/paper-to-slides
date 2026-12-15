# 构建后核验（verification）与渲染记录

`pptx_verify.py` 做机械检查与导出渲染。人工（Agent）复核语义层。

## 自动检查（python pptx_verify.py --deck work/deck.pptx --plan work/plan.json --work work/ --out work/verify/）
- 文件可打开、页数 ≤ slide_limit、页数与 plan 一致。
- 每张图/表：figures.json 有记录、图片文件存在、题注前 60 字符能在 paper.txt 找到。
- 每个 point 中的数字能在 paper.txt 找到（找不到只告警——可能来自图内文字，需人工确认）。
- 每页（除 title）有备注；溢出审计（字体度量）；字体可用性。
- 渲染：soffice → PDF → pdftoppm 生成 PNG 预览；Windows 无 soffice 时用 PowerPoint COM。
  输出 work/verify/render_record.json。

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
