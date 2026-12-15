# 模板约束与版面适配（template-method）

案例提供的模板是「真实母版/版式可编辑模板」。规则：**只写页面级内容，
不改母版、不改版式、不改主题配色**。模板可能有起始 deck（已有内容页），
需要逐页判断「复用改页」还是「新增页」。

## 1. 先盘点模板
```
python /skills/weekly-skill/scripts/pptx_inspect.py <template.pptx> -o work/template.json
```
阅读 template.json：
- slide_size、theme（配色与字体）、每个 layout 的 name 与 placeholders（idx/type/x/y/w/h）。
- existing_slides：起始 deck 已有页的标题与文本。
记录 theme 的 major/minor 字体到 plan.json meta.theme_fonts，例如
`{"major":{"latin":"Calibri","ea":"微软雅黑"},"minor":{...}}`。

## 2. 版式映射（写进 plan.json 每页 layout）
- purpose → 版式名：title→含 "Title" 的版式；section→"Section"；
  其余→"Title and Content" / "Content"；无合适版式时按 placeholder 类型就近选。
- layout.placeholders 显式列出 idx→role：role ∈ title/body/subtitle/figure1/figure2/footer。
- 起始 deck 已有可复用页：layout.edit_existing_slide = 页序号，
  需要清掉旧图/旧文本框时 layout.clear_existing = true。
- 模板无 body 占位符：脚本会画一个文本框（记录到 CHANGE_LOG）。

## 3. 版式纪律
- 标题 ≤ 2 行；内容页标题字号由脚本在占位符默认字号内自动收缩（下限 22pt），
  收缩记录写入 build_report。
- 正文 14–16pt 起，脚本按字体度量自动收缩，超限时自动删掉优先级最低的 point
  （先删 level 1 再删最后一条 level 0），删除内容记录到 CHANGE_LOG.md。
- 配图放在内容区右列（有图时正文占左 40%）；图下方 9–10pt 斜体题注：
  “Fig. N (paper p.X)[: 题注摘要]”，schematic 追加 [schematic]。
- 页脚：plan.json meta.footer 写短标签（如“Author, Venue Year”），
  脚本写入版式 footer 占位符；页脚不写长句。
- 颜色只用模板主题色（template.json theme 中的配色）；脚本默认不设文字颜色，
  继承占位符样式；题注固定中性灰。

## 4. 字号与可读性底线
标题 ≥ 22pt、正文 ≥ 14pt、图题注 ≥ 9pt。宁可删点、合页，不可无限缩字。
