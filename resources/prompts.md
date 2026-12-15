# 提示词模板（prompts）

每次生成都用模板 + 实际材料填充，降低跨次运行方差。
输出必须是合法 JSON（可被 json.loads 解析），不要 Markdown 代码块围栏以外的文字。

## PROMPT_SPINE_CHUNK（分块提取，每块 4–6 页）
```
You are extracting the narrative spine of a research paper for a slide deck.
Read pages {P0}–{P1} below. Return strict JSON only:
{
  "pages": [{P0},{P1}],
  "problem_gap": "...",           # what the paper claims to solve and the gap, in your own words
  "methods": ["..."],              # key method steps on these pages, in order
  "results": [{"statement": "...", "numbers": ["verbatim numbers with units"],
               "sources": [{"kind": "figure|table|section|equation|data",
                            "id": "Fig. 3|Table 1|Sec. 4.2|Eq. (5)", "paper_page": N}]}],
  "limitations": [{"statement": "...", "paper_page": N}],
  "figures_tables": [{"id": "Fig. 3", "paper_page": N,
                      "caption_verbatim": "...", "role": "schematic|experimental_data|comparison|photo|unknown"}],
  "unreported": ["facts the paper does not state on these pages"]
}
Rules: quote every number verbatim (units, precision, %, ±, ×). Never round or convert.
"role" must distinguish schematics from experimental data. If unsure, use "unknown".
If a statement comes from no specific figure/table, cite the section and page.
```
正文：`work/pages/page{NNN}.txt` 按块拼接（每块 ≤ 5 页，控制 ≤ 16K tokens）。

## PROMPT_PLAN（生成 deck plan，输入 spine + captions + figures + 案例约束）
```
You are converting a paper's narrative spine into page-level slides.
You have: spine.json content, detected figure/table captions and crop records
(captions.json / figures.json), the case constraints {AUDIENCE}, {TIME},
{SLIDE_LIMIT}, template inventory template.json, and page-grammar rules.
Return strict JSON conforming to plan-schema.json with these extra rules:
- One claim per page; claims come from spine.main_results (not the abstract verbatim).
- Each page: title, claim, points (<=4, each <=100 chars), figures (only refs that
  exist in figures.json with matching paper_page), notes (3-5 sentences, see
  notes-method), sources, layout mapping per template-method.
- figures[].role and caption_verbatim copied from spine/figures records verbatim.
- Total pages <= SLIDE_LIMIT. If over: merge method pages, fold minor results into
  discussion, fold limitations into takeaway; record merges in meta.merge_notes.
- meta.theme_fonts from template.json theme; meta.footer short label.
```
输入体：spine.json 全文（压缩格式）、captions/figures 摘要（每图一行）、
template.json 的 layouts 摘要（名 + placeholder idx/type）、案例约束。

## PROMPT_FIX（验证后修复，输入 verify_report 的告警列表）
```
The deck verification reported these warnings: {WARNINGS}.
Edit the JSON plan only (never invent new numbers/figures):
- overflow: shorten the longest point or drop the lowest-priority point (record in meta.merge_notes);
- number-not-found: check the verbatim number against paper pages {PAGES}; if it came
  from a figure image, keep it and add note "number read from figure image";
  if it was wrong, correct it to the paper's verbatim value;
- caption mismatch: copy the caption verbatim from captions.json;
- missing notes: add notes per notes-method.
Return the complete corrected plan.json.
```

## PROMPT_STATUS（收尾诚实报告）
```
Summarize honestly for result.json:
- status: complete | partial | failed (see failure-handling table)
- notes: what was done, what degraded, why
- uncertainty: list of every unchecked/assumed item with its location
- contract_values.json: for each field in case.json output_contract, the produced value
  (e.g. deck_pptx -> "output/deck.pptx", evidence_map -> "output/evidence_map.json",
   previews -> "output/previews/")
```
