# -*- coding: utf-8 -*-
"""Generate local validation cases for the improved pdf_pages.py:
  zh_paper.pdf   Chinese, real text layer, 1 raster figure + 1 table, captions 图1/表1
  scanned_en.pdf English, IMAGE-ONLY (no text layer) - exercises the OCR fallback
  two_col.pdf    two-column layout, figure+caption in the right column
"""
import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
import numpy as np
from matplotlib.backends.backend_pdf import PdfPages
from matplotlib.offsetbox import OffsetImage, AnnotationBbox
from matplotlib.font_manager import FontProperties
from PIL import Image
import io

ZH_FONT = FontProperties(fname=r"C:\Windows\Fonts\simhei.ttf")
EN_FONT = FontProperties(fname=r"C:\Windows\Fonts\arial.ttf")

A4 = (8.27, 11.69)


def _blank_ax(h_in=11.69):
    fig = plt.figure(figsize=(8.27, h_in), dpi=200)
    ax = fig.add_axes([0, 0, 1, 1])
    ax.set_xlim(0, 8.27)
    ax.set_ylim(0, h_in)
    ax.axis("off")
    return fig, ax


def _wrap_cn(s, width=44):
    """Wrap a CJK string at fixed width so matplotlib renders it without clipping."""
    out = []
    for ch in s.split("\n"):
        while len(ch) > width:
            out.append(ch[:width])
            ch = ch[width:]
        out.append(ch)
    return "\n".join(out)


def _put(ax, x, y, s, fp, size=11, ha="left"):
    if any("\u2e80" <= c <= "\u9fff" for c in s):
        s = _wrap_cn(s)
    ax.text(x, y, s, fontproperties=fp, fontsize=size, ha=ha, va="top",
            transform=ax.transData, linespacing=1.35)


def _plot_png(labels_zh=True):
    buf = io.BytesIO()
    fig, a = plt.subplots(figsize=(4.6, 3.0), dpi=150)
    x = np.arange(1, 9)
    a.plot(x, 14.2 - 1.35 * (x - 1), "o-", label="基线" if labels_zh else "baseline")
    a.plot(x, 12.4 - 1.15 * (x - 1) - 0.25 * np.sin(x), "s-",
           label="本方法" if labels_zh else "ours")
    a.set_xlabel("注意力头数" if labels_zh else "attention heads", fontsize=9)
    a.set_ylabel("错误率 (%)" if labels_zh else "error rate (%)", fontsize=9)
    a.legend(fontsize=8)
    a.grid(alpha=0.3)
    fig.savefig(buf, format="png", dpi=150, bbox_inches="tight")
    plt.close(fig)
    buf.seek(0)
    return buf


def _table_png(labels_zh=True):
    buf = io.BytesIO()
    fig, a = plt.subplots(figsize=(4.8, 1.7), dpi=150)
    a.axis("off")
    if labels_zh:
        data = [["参数", "基线", "本方法"], ["dmodel", "256", "512"], ["注意力头", "4", "8"],
                ["训练步数", "80,000", "100,000"], ["错误率", "12.4%", "8.7%"]]
    else:
        data = [["setting", "baseline", "ours"], ["dmodel", "256", "512"], ["heads", "4", "8"],
                ["steps", "80,000", "100,000"], ["error", "12.4%", "8.7%"]]
    t = a.table(cellText=data, loc="center")
    t.auto_set_font_size(False)
    t.set_fontsize(8)
    t.scale(1, 1.5)
    fig.savefig(buf, format="png", dpi=150, bbox_inches="tight")
    plt.close(fig)
    buf.seek(0)
    return buf


def make_zh():
    fig, ax = _blank_ax()
    _put(ax, 4.135, 10.6, "基于注意力机制的低时延语音识别方法", ZH_FONT, 17, "center")
    _put(ax, 4.135, 10.0, "张三、李四（示例论文，本地验证用）", ZH_FONT, 10, "center")
    _put(ax, 0.7, 9.2, "摘要：循环神经网络按时间步串行计算，制约了语音识别的训练并行度与推理时延。"
         "本文提出一种完全基于自注意力机制的语音识别模型，将任意两帧之间的计算路径缩短为常数级。"
         "在 12.4% 的基线错误率上，本方法降至 8.7%，训练时间从 72 小时缩短到 12 小时。", ZH_FONT, 10)
    _put(ax, 0.7, 7.9, "1 引言", ZH_FONT, 13)
    _put(ax, 0.7, 7.4, "现有主流系统普遍采用循环网络或卷积网络编码器，序列位置之间的信息传递随距离线性增长，"
         "长序列上的批处理规模受限。注意力机制已被用于编码器-解码器的连接处，但尚未成为主干结构。", ZH_FONT, 10)
    _put(ax, 0.7, 6.2, "2 方法", ZH_FONT, 13)
    _put(ax, 0.7, 5.7, "模型由 8 层编码器与 8 层解码器组成，每层包含多头注意力与逐位置前馈网络。"
         "模型维度 dmodel = 512，注意力头数可在 {1, 2, 4, 8, 16} 中选择，训练共 100,000 步。"
         "位置信息由正弦位置编码提供。", ZH_FONT, 10)
    png = _plot_png(True)
    img = Image.open(png)
    oi = OffsetImage(img, zoom=0.62)
    ab = AnnotationBbox(oi, (4.135, 4.0), frameon=False)
    ax.add_artist(ab)
    _put(ax, 0.7, 1.9, "图 1 不同注意力头数下的识别错误率对比", ZH_FONT, 9.5)
    _put(ax, 0.7, 1.5, "横轴为注意力头数，纵轴为验证集错误率；阴影为标准差。", ZH_FONT, 9)
    with PdfPages("zh_paper.pdf") as pdf:
        pdf.savefig(fig)
        plt.close(fig)
        # ---- page 2: table + results + conclusion
        fig, ax = _blank_ax()
        _put(ax, 0.7, 10.6, "3 实验结果", ZH_FONT, 13)
        _put(ax, 0.7, 10.1, "表 1 给出基线与本方法的配置对比。在相同训练预算下，本方法的字符错误率为 8.7%，"
             "相对基线降低 29.8%（从 12.4% 降至 8.7%），训练时间缩短到 12 小时。", ZH_FONT, 10)
        tpng = _table_png(True)
        img = Image.open(tpng)
        oi = OffsetImage(img, zoom=0.68)
        ab = AnnotationBbox(oi, (4.135, 7.6), frameon=False)
        ax.add_artist(ab)
        _put(ax, 0.7, 5.4, "表 1 模型结构与训练参数对比", ZH_FONT, 9.5)
        _put(ax, 0.7, 4.9, "4 结论", ZH_FONT, 13)
        _put(ax, 0.7, 4.4, "实验表明，完全去除循环结构后模型仍可取得更低的错误率与更短的训练时间。"
             "后续工作将把该结构推广到图像与文本等多模态任务。论文未报告不同随机种子下的方差。", ZH_FONT, 10)
        pdf.savefig(fig)
        plt.close(fig)
    print("wrote zh_paper.pdf, 2 pages (vector text layer)")


def make_scanned_en():
    """English image-only PDF: same content style, no text layer at all."""
    fig, ax = _blank_ax()
    _put(ax, 4.135, 10.6, "Low-Latency Speech Recognition with Attention Alone", EN_FONT, 16, "center")
    _put(ax, 4.135, 10.0, "A. Author, B. Author (synthetic validation paper)", EN_FONT, 9, "center")
    _put(ax, 0.7, 9.2, "Abstract. Recurrent models process speech frames sequentially, which limits "
         "training parallelism and inference latency. We replace recurrence with self-attention, "
         "reducing the path between any two frames to a constant. The word error rate drops from "
         "12.4% to 8.7% while training time shrinks from 72 hours to 12 hours.", EN_FONT, 10)
    _put(ax, 0.7, 7.6, "1 Introduction", EN_FONT, 12)
    _put(ax, 0.7, 7.1, "State-of-the-art systems connect RNN or CNN encoders with attention. "
         "Attention has not been used as the backbone itself.", EN_FONT, 10)
    _put(ax, 0.7, 5.9, "2 Method", EN_FONT, 12)
    _put(ax, 0.7, 5.4, "The model stacks 8 encoder and 8 decoder layers of multi-head attention and "
         "position-wise feed-forward blocks with dmodel = 512. The number of heads is chosen from "
         "1, 2, 4, 8, 16 and training runs for 100,000 steps.", EN_FONT, 10)
    png = _plot_png(False)
    oi = OffsetImage(Image.open(png), zoom=0.62)
    ax.add_artist(AnnotationBbox(oi, (4.135, 3.9), frameon=False))
    _put(ax, 0.7, 1.8, "Figure 1 Error rate versus the number of attention heads", EN_FONT, 9)
    _put(ax, 0.7, 1.4, "Error bars show one standard deviation over three seeds.", EN_FONT, 9)
    fig.savefig("case_en_page1.png", dpi=150)
    plt.close(fig)
    fig, ax = _blank_ax()
    _put(ax, 0.7, 10.6, "3 Results", EN_FONT, 12)
    _put(ax, 0.7, 10.1, "Table 1 compares the baseline with our configuration. At an equal training "
         "budget our model reaches an 8.7% error rate, a relative reduction of 29.8%, and trains "
         "in 12 hours.", EN_FONT, 10)
    oi = OffsetImage(Image.open(_table_png(False)), zoom=0.68)
    ax.add_artist(AnnotationBbox(oi, (4.135, 7.6), frameon=False))
    _put(ax, 0.7, 5.4, "Table 1 Model configurations and training cost", EN_FONT, 9)
    _put(ax, 0.7, 4.9, "4 Conclusion", EN_FONT, 12)
    _put(ax, 0.7, 4.4, "Removing recurrence entirely still yields a lower error rate and shorter "
         "training time. The paper does not report variance across seeds.", EN_FONT, 10)
    fig.savefig("case_en_page2.png", dpi=150)
    plt.close(fig)
    pages = [Image.open("case_en_page1.png").convert("RGB"),
             Image.open("case_en_page2.png").convert("RGB")]
    pages[0].save("scanned_en.pdf", save_all=True, append_images=pages[1:], resolution=200)
    print("wrote scanned_en.pdf, 2 pages (image-only)")


def make_two_col():
    fig, ax = _blank_ax()
    _put(ax, 4.135, 10.6, "Two-Column Layout Test", EN_FONT, 14, "center")
    col_w = 3.4
    left = 0.7
    right = 4.17
    txt = ("Column text with a full sentence of filler words so that the paragraph has a "
           "realistic shape inside a narrow column. Attention mechanisms shorten paths.")
    _put(ax, left, 9.6, txt + " " + txt, EN_FONT, 8.5)
    _put(ax, right, 9.6, txt + " " + txt, EN_FONT, 8.5)
    _put(ax, left, 7.0, "We measure accuracy while increasing the number of epochs. The curve "
         "saturates after 12 epochs, matching the convergence analysis in Section 2.", EN_FONT, 8.5)
    _put(ax, right, 7.0, "The right column hosts the figure. Its caption sits directly below "
         "the panel and stays inside the column margins.", EN_FONT, 8.5)
    buf = io.BytesIO()
    fig2, a2 = plt.subplots(figsize=(3.0, 2.0), dpi=150)
    e = np.arange(1, 16)
    a2.plot(e, 90 * (1 - np.exp(-e / 5.0)), "o-")
    a2.set_xlabel("epochs", fontsize=8)
    a2.set_ylabel("accuracy (%)", fontsize=8)
    fig2.savefig(buf, format="png", dpi=150, bbox_inches="tight")
    plt.close(fig2)
    buf.seek(0)
    oi = OffsetImage(Image.open(buf), zoom=1.0)
    ax.add_artist(AnnotationBbox(oi, (right + col_w / 2, 4.6), frameon=False))
    _put(ax, right, 2.3, "Fig. 1 Accuracy versus epochs on the validation set", EN_FONT, 8.5)
    _put(ax, right, 2.0, "Saturation after 12 epochs; shaded area is one standard deviation.", EN_FONT, 8)
    with PdfPages("two_col.pdf") as pdf:
        pdf.savefig(fig)
        plt.close(fig)
    print("wrote two_col.pdf, 1 page (vector text layer)")


if __name__ == "__main__":
    make_zh()
    make_scanned_en()
    make_two_col()
