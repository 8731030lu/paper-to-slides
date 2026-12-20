# 页级语法（page-grammar）：把主线变成可讲的页

一页一个主张（claim）。页面不是段落切片：每页有自己的 claim、
支撑它的要点（points）与图（figures），讲完这一页听众应当带走一句话。

## 页面组成
- claim：一句话主张（EN ≤ 180 字符 / ZH ≤ 90 字），是页面标题或标题下的结论句。
- points：≤ 4 条（上限 5），每条 ≤ 100 字符（ZH ≤ 60 字），level 0/1 两级；
  每条 point 都有 sources。point 是证据短语，不是完整句，禁止复制摘要句子。
- figures：≤ 3 张，来自 work/figures.json 的记录；字段 ref / paper_page /
  caption_verbatim / display / role。
- notes：讲解备注（见 notes-method.md），与页面文字不重复。
- sources：本页全部来源（图/表/章节/页码），写入 evidence_map。

## 页序模板（按目的裁剪，页数受 case 的 slide_limit 约束）
1. title（论文标题逐字、第一作者 et al.、出处/年份、汇报人）
2. outline（必须与最终页集逐项一致）
3. context/动机（问题与 gap，指向 Intro 页码）
4. question（研究问题/目标，1 句）
5-6. method（管线顺序与论文方法节一致；只放讲得清的关键步）
7-n. results（每条主结论一页：claim + 关键数字 + 对应图/表）
n+1. discussion/limitation（论文承认的限制）
last. takeaway + thanks

## 数字与单位规则（红线）
- 数字、单位、精度与论文逐字一致；保留 %、±、×、上下标含义；写明百分比基数
  （如“87.2% (n=124)”；论文没给 n 就不写）。
- 图题注下方标注“Fig. 3 (paper p.7)”；示意图显式标注 [schematic]，不得当作实验数据展示。
- 每张上页的图必须能在论文中找到同编号的图，题注与 figures.json 的 caption_verbatim 相符。

## 信息密度
- 每页 points ≤ 4 条；总字数 EN ≤ 120 词 / ZH ≤ 260 字。
- 长句拆为短语；动词开头；同一页只谈一个主张。
- 公式只放结论性的一条，标注论文编号（Eq. (3), paper p.5）。
- **公式用 ASCII 安全形式**：上标写 ^T/^2（不写 ᵀ/²），根号写 sqrt(...)，集合/求和写
  Set/Sum 或单词，避免修饰字母与稀有数学符号在平台字体下变豆腐块；pptx_verify.py
  会扫描并告警（risky_glyphs）。

## 页数预算
- 若 case 给时长：约 1 页/分钟，扣除 title/outline/thanks 后为内容页上限。
- 若超出 slide_limit：合并规则——method 子页合并、次要结果并入 discussion、
  limitation 并入 takeaway；记录合并原因到 plan.json meta.merge_notes。
