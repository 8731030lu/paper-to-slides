# paper-to-slides

把科研论文转成**可讲解、证据可回溯、可编辑**的学术 PPT 的 Agent Skill：
从论文提取主线，按页组织主张，把每页内容锚定到论文的图/表/章节与行号，
在给定模板内排布并做溢出自检，生成与页面文字分离的讲解备注，导出 PDF/PNG
预览，并把证据映射、行号溯源与渲染记录一并交付，使他人能够逐页复核。

## 快速开始

1. 安装依赖：Python 3.8+，`pip install python-pptx pillow`；
   系统工具 pdftotext/pdftoppm（poppler）、soffice（LibreOffice，渲染导出用，
   缺失时如实记录）；扫描件 OCR 需要 tesseract（eng/chi_sim 语言包）。
2. 把本目录作为 Skill 安装（评测环境挂载在 `/skills/weekly-skill`），
   按 `SKILL.md` 的 8 步流程运行；输入为 `/input/case.json`（论文 PDF、PPTX 模板、
   听众/时长/页数约束、output_contract），输出到 `/app/output`。
3. 本地最小验证：生成测试论文后跑提取与构建脚本，示例见 `examples/`。

## 产物（/app/output）

| 文件 | 作用 |
|-|-|
| `deck.pptx` / `deck.pdf` / `previews/*.png` | 可编辑源文件 + 渲染导出 + 逐页预览 |
| `result.json` | 回显 output_contract 全部字段 + case_id + 状态/来源/不确定性/变更/文件清单 |
| `plan.json` | 页级计划（一页一主张、图引用、备注、版式映射） |
| `evidence_map.json` | 每页证据映射（图/表/章节 + 行号溯源） |
| `provenance.json` | 每个数字/题注在论文中的 P页:L行 命中记录 |
| `spine.json` / `verify_report.json` / `render_record.json` / `CHANGE_LOG.md` | 主线、核验报告、渲染记录、自动改动记录 |

## 验证

- 四案例矩阵（英文文本层 / 中文文本层 / 扫描件 OCR / 双栏版面）全绿：
  图/表检出 14/14，deck 0 阻断 0 告警，65 条行号溯源，视觉复核通过。
- 与无 Skill 代理基线的本地对照见 `resources/benchmark.md`。

## 局限

- 语义层（主线是否与论文贡献一致）由模型判断，脚本只做机械核对；
  加密 PDF 只能降级；公式建议使用 ASCII 安全形式（核验脚本会扫描告警）；
  纯矢量图形（无位图墨迹）的裁剪会如实标记省略。

## License

MIT
