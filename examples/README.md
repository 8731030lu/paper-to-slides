# Examples

最小可复跑案例与本地对照基准脚本。

- `make_cases.py`：生成本地验证夹具（中文文本层论文 `zh_paper.pdf`、
  英文纯图像扫描件 `scanned_en.pdf`、双栏版面 `two_col.pdf`），
  用于复现「四案例验证矩阵」中的三个合成案例。
- `plan_zh.json`：中文案例的页级计划金标准（配合 `scripts/pptx_build.py` 使用）。
- `plan.json`：英文案例（arXiv:1706.03762，从 arxiv.org 下载 PDF）的页级计划
  金标准，含 claim_check 通过后的精确页码引用。
- `naive_baseline.py`：无 Skill 代理基线（段落直贴默认模板），
  与 `resources/benchmark.md` 的对照方法一致。

复现步骤（Windows 需 SimHei 字体；其余平台可用任意中文字体替换
`make_cases.py` 内的 `ZH_FONT` 路径）：

```bash
pip install python-pptx pillow matplotlib
python examples/make_cases.py
python scripts/pdf_pages.py zh_paper.pdf -o work_zh
python scripts/claim_check.py --plan examples/plan_zh.json --paper work_zh/paper.txt \
    --out work_zh/claim_check.json
python scripts/pptx_build.py --template <你的模板> --plan examples/plan_zh.json \
    --work work_zh --deck work_zh/deck_zh.pptx
```
