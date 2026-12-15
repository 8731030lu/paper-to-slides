# 论文主线提取方法（spine-method）

目标：从论文里提取「问题 → 方法 → 证据 → 结论 → 限制」的叙事主线，
区分主结论与支撑细节，并让每条主张都能回溯到论文的图/表/章节/页码。
这是结构重写的第一层，不是摘要压缩。

## 输入
- `work/paper.txt`（全文）或按页读取 `work/pages/pageNNN.txt`
- `work/captions.json`（自动检测到的图/表题注）与 `work/figures.json`（图/表裁剪记录）
- 案例约束（听众、时长、页数上限）来自 `/input/case.json`

## 步骤
1. 分块通读。每块约 4–6 页，逐块执行「提取」提示（见 prompts.md 的 PROMPT_SPINE_CHUNK），
   输出块级 JSON 记录。块与块之间保留页码边界。
2. 汇总所有块级记录，回答「提取」提示中的全局问题，写 `work/spine.json`。
3. 用 `work/captions.json` 校验：spine 里引用的每个图/表编号都真实存在；
   每条图/表引用带上 paper_page 与题注原文（verbatim）。
4. 检查一致性：spine 中的数字必须与 paper.txt 中的原文逐字一致（含单位、
   精度、百分号、±、×、上标写法）。不允许换算、四舍五入或“约等于”改写。

## 主线判据（写进 spine.json 的 rationale 字段）
- question：论文要解决什么问题；gap：与已有工作的差别（论文自己声称的即可）。
- approach：核心做法一句话 + 关键条件（数据集/假设/参数范围）。
- main_results：主结论列表，每条 statement 后必须跟 sources（kind/id/paper_page）。
- support：支撑性细节（次要数字、消融等），不进入主线页，放在 evidence 备选区。
- limitations：论文明确承认的限制（逐条带出处页码）。
- unknown：论文未给出的信息（明确写“论文未报告”），禁止补造。

## 输出文件 work/spine.json 的结构（详见 result-schema.json 的 spine 定义）
```
{
  "case_id": "...",
  "question": "...", "gap": "...", "approach": "...",
  "main_results": [{"statement": "...", "numbers": ["87.2%"], "sources": [{"kind":"table","id":"Table 1","paper_page":7}]}],
  "support": [ ...同结构... ],
  "limitations": [{"statement":"...", "paper_page":9}],
  "unknown": ["..."],
  "rationale": "主线取舍说明：为什么这些结果构成主线"
}
```

## 红线
- 不把摘要原句照搬进 spine；用页级主张的语言重写（见 page-grammar.md）。
- 不把示意图当数据：figures.json 中没有 role 字段，role 由你根据题注与上下文判断，
  写入 plan.json 的 page.figures[].role（schematic / experimental_data / comparison / photo / unknown）。
- 不把他人结果写成本文结果：sources 必须落在本文页码内。
