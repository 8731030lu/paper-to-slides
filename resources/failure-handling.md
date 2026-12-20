# 异常处理表（failure-handling）

原则：**如实记录、降级交付、绝不伪造**。任何异常都写进 result.json 的
status/uncertainty/change_log，部分成果（plan.json、evidence_map.json、spine.json）
也要交付。

| 异常 | 处置 | 交付状态 |
|-|-|-|
| PDF 加密/打不开 | pdftotext 会报错；先尝试密码为空，失败则停止文本提取，报告加密 | partial |
| PDF 无文本层（扫描件） | pdf_pages.py 自动用 tesseract（eng/chi_sim）重建文本层与词框；识别质量写进 meta.json/uncertainty，数字以页面原图为准 | complete（含告警） |
| tesseract 缺失或无语言包 | 按页渲染成图、只做图页；figures.json 标注 reason | partial |
| pdftotext 缺失 | 用 pdftoppm 渲染页面 + tesseract OCR 重建文本；两者都缺则只有页面图，无文本层 | partial |
| pdftoppm 缺失 | 无页面渲染与裁剪图；图/表位置未知时 figures.json 标记 display=omit | partial |
| 图裁剪失败/置信度低 | figures.json 已记录 confidence 与 reason；页面显示占位框“Fig N — see paper p.X”，不编造图 | complete（含告警） |
| 模板文件缺失/损坏 | `pptx_build.py --template` 缺省时用内置默认版式生成；CHANGE_LOG 记录 | complete（含告警） |
| 模板版式不足（无 body/ph） | 自动画文本框，保持主题字体；记录到 CHANGE_LOG | complete（含告警） |
| 字体缺失 | verify 记录替换关系；换机打开提示放 render_record | complete（含告警） |
| 溢出无法消除 | 脚本先缩字（至底线）再删最低优先级 point；仍溢出则告警并在 uncertainty 中列明 | complete（含告警） |
| 页数超 slide_limit | 阻断（exit 2）；按 page-grammar 合并规则改 plan.json 重跑 | 修复后交付 |
| pip install python-pptx 失败 | 无法生成 pptx；交付 plan/evidence/spine + 说明，状态 partial | partial |
| 渲染器不存在（无 soffice/无 PowerPoint） | 交付源文件与版面度量报告，render_record.method=none | partial（仅渲染缺失） |
| 案例输出契约字段不明 | make_result.py 会回显契约字段并标注 note；默认字段兜底 | complete |

## 触发失败后的通用步骤
1. 读脚本 stderr，定位是哪个环节。
2. 按上表选处置；能重试的重试一次（同策略最多两次，之后换策略）。
3. 把原因与处置写入 status.json 的 notes 与 uncertainty.json。
4. 仍产出 plan/evidence/spine 并打包交付——部分成果比空手好。
