import io
import os
from pptx import Presentation
from pptx.util import Inches, Pt
from pptx.dml.color import RGBColor
from pptx.enum.text import PP_ALIGN, MSO_ANCHOR
from pptx.enum.shapes import MSO_SHAPE
from pptx.oxml.xmlchemy import OxmlElement
from PIL import Image

Image.MAX_IMAGE_PIXELS = None

BASE_DIR = os.path.dirname(os.path.abspath(__file__))
REPO_DIR = os.path.dirname(BASE_DIR)
ASSETS_DIR = os.path.join(BASE_DIR, "assets")
TEMPLATE_PATH = os.path.join(ASSETS_DIR, "tsinghua_template.pptx")
MEDIA_DIR = ASSETS_DIR
OUT_DIR = BASE_DIR
os.makedirs(OUT_DIR, exist_ok=True)
OUT_PATH = os.path.join(OUT_DIR, "面向LLM量化的多精度硬件架构设计与算力配比研究_中期答辩.pptx")

# Project figures & architecture diagrams
FIG_DP_ARCH = os.path.join(ASSETS_DIR, "DP_architecture_1:2:4.png")
FIG_DP_148 = os.path.join(ASSETS_DIR, "DP_architecture_1:4:8.png")
FIG_DSE_ARCH = os.path.join(ASSETS_DIR, "dse_architecture.png")
FIG_WIDTH_SWEEP = os.path.join(REPO_DIR, "lab", "shift_width", "figures", "out", "s3_s6_width_sweep.png")
FIG_DIMK_EFF = os.path.join(REPO_DIR, "figure", "dp_dimk_select", "out", "dp_top_dimk_area_efficiency_20261204.png")
FIG_11_RATIOS = os.path.join(REPO_DIR, "figure", "DP_area_power", "out", "dp_area_power_11_ratios_20261204.png")

# Latest midterm_dp6 DSE figures
MIDTERM_DSE_DIR = os.path.join(REPO_DIR, "ratio_dse", "results", "midterm_dp6")
FIG_DSE_11TO6 = os.path.join(MIDTERM_DSE_DIR, "hardware_11to6_screening.png")
FIG_DSE_MIX = os.path.join(MIDTERM_DSE_DIR, "workload_precision_mix.png")
FIG_QWEN3_CURVE = os.path.join(MIDTERM_DSE_DIR, "qwen3_32b", "speedup_curve.png")
FIG_QWEN3_PARETO = os.path.join(MIDTERM_DSE_DIR, "qwen3_32b", "pareto_strategy.png")
FIG_DS_CURVE = os.path.join(MIDTERM_DSE_DIR, "deepseek_v41", "speedup_curve.png")
FIG_DS_PARETO = os.path.join(MIDTERM_DSE_DIR, "deepseek_v41", "pareto_strategy.png")
FIG_DSE_SENS = os.path.join(
    REPO_DIR, "ratio_dse", "results", "a0.327_g0.65_la1.0_lp1.0_dp6",
    "multi_model_figures", "fig4_alpha_gamma_minimax.png",
)

# Tsinghua Palette
PURPLE = RGBColor(0x82, 0x31, 0x8E)      # Official Tsinghua Purple
DARK_PURPLE = RGBColor(0x55, 0x1A, 0x64)
LIGHT_PURPLE = RGBColor(0xF6, 0xF0, 0xF8)
BORDER_PURPLE = RGBColor(0xD3, 0xB3, 0xDA)
TEXT_DARK = RGBColor(0x22, 0x22, 0x22)
TEXT_GRAY = RGBColor(0x55, 0x55, 0x55)
TEXT_MUTED = RGBColor(0x77, 0x77, 0x77)
BG_LIGHT = RGBColor(0xF8, 0xF9, 0xFB)
BORDER_GRAY = RGBColor(0xDC, 0xE0, 0xE6)
ACCENT_BLUE = RGBColor(0x1D, 0x4E, 0xD8)
LIGHT_BLUE = RGBColor(0xEF, 0xF6, 0xFF)
ACCENT_GREEN = RGBColor(0x0F, 0x76, 0x6E)
LIGHT_GREEN = RGBColor(0xF0, 0xFD, 0xFA)
ACCENT_ORANGE = RGBColor(0xC2, 0x41, 0x0C)
LIGHT_ORANGE = RGBColor(0xFF, 0xF7, 0xED)
WHITE = RGBColor(0xFF, 0xFF, 0xFF)

FONT_CN = "微软雅黑"
FONT_EN = "Arial"


def remove_slide(prs, index):
    rId = prs.slides._sldIdLst[index].rId
    prs.part.drop_rel(rId)
    del prs.slides._sldIdLst[index]


def set_notes(slide, notes_text):
    notes_slide = slide.notes_slide
    tf = notes_slide.notes_text_frame
    tf.clear()
    tf.text = notes_text.strip()


def hide_slide(slide):
    slide._element.set("show", "0")


def set_slide_title(slide, title_text, font_size=21):
    for sh in slide.placeholders:
        if sh.placeholder_format.idx == 0:
            sh.left = Inches(0.30)
            sh.top = Inches(0.09)
            sh.width = Inches(10.2)
            sh.height = Inches(0.65)
            tf = sh.text_frame
            tf.clear()
            tf.word_wrap = True
            p = tf.paragraphs[0]
            r = p.add_run()
            r.text = title_text
            r.font.name = FONT_CN
            r.font.size = Pt(font_size)
            r.font.bold = True
            return


def add_picture_fit(slide, img_path, left, top, max_w, max_h, center_h=True, center_v=True, max_px=2400):
    im = Image.open(img_path)
    iw, ih = im.size
    ratio = min(max_w / iw, max_h / ih)
    w = iw * ratio
    h = ih * ratio
    x = left + (max_w - w) / 2.0 if center_h else left
    y = top + (max_h - h) / 2.0 if center_v else top
    if max(iw, ih) > max_px:
        scale = max_px / float(max(iw, ih))
        resized = im.resize((max(1, int(iw * scale)), max(1, int(ih * scale))), Image.LANCZOS)
        buf = io.BytesIO()
        resized.save(buf, format="PNG", optimize=True)
        buf.seek(0)
        return slide.shapes.add_picture(buf, Inches(x), Inches(y), width=Inches(w), height=Inches(h))
    return slide.shapes.add_picture(img_path, Inches(x), Inches(y), width=Inches(w), height=Inches(h))


def add_card(slide, left, top, width, height, fill_color=BG_LIGHT, border_color=BORDER_GRAY, radius=0.04, border_pt=1.0):
    sh = slide.shapes.add_shape(MSO_SHAPE.ROUNDED_RECTANGLE, Inches(left), Inches(top), Inches(width), Inches(height))
    sh.adjustments[0] = radius
    sh.fill.solid()
    sh.fill.fore_color.rgb = fill_color
    if border_color:
        sh.line.color.rgb = border_color
        sh.line.width = Pt(border_pt)
    else:
        sh.line.fill.background()
    sh.shadow.inherit = False
    return sh


def add_tag_bar(slide, left, top, width, height, text, fill_color=PURPLE, text_color=WHITE, font_size=12.5):
    sh = slide.shapes.add_shape(MSO_SHAPE.ROUNDED_RECTANGLE, Inches(left), Inches(top), Inches(width), Inches(height))
    sh.adjustments[0] = 0.18
    sh.fill.solid()
    sh.fill.fore_color.rgb = fill_color
    sh.line.fill.background()
    tf = sh.text_frame
    tf.word_wrap = True
    tf.margin_left = Inches(0.10)
    tf.margin_right = Inches(0.10)
    tf.margin_top = Inches(0.03)
    tf.margin_bottom = Inches(0.03)
    tf.vertical_anchor = MSO_ANCHOR.MIDDLE
    p = tf.paragraphs[0]
    p.alignment = PP_ALIGN.CENTER
    r = p.add_run()
    r.text = text
    r.font.name = FONT_CN
    r.font.size = Pt(font_size)
    r.font.bold = True
    r.font.color.rgb = text_color
    return sh


def add_textbox(slide, left, top, width, height, lines, default_size=12.5, default_color=TEXT_DARK, line_spacing=1.18, align=PP_ALIGN.LEFT):
    tb = slide.shapes.add_textbox(Inches(left), Inches(top), Inches(width), Inches(height))
    tf = tb.text_frame
    tf.word_wrap = True
    tf.margin_left = Inches(0.04)
    tf.margin_right = Inches(0.04)
    tf.margin_top = Inches(0.02)
    tf.margin_bottom = Inches(0.02)
    for idx, item in enumerate(lines):
        p = tf.paragraphs[0] if idx == 0 else tf.add_paragraph()
        p.alignment = align
        p.line_spacing = line_spacing
        p.space_after = Pt(4)
        if isinstance(item, str):
            r = p.add_run()
            r.text = item
            r.font.name = FONT_CN
            r.font.size = Pt(default_size)
            r.font.color.rgb = default_color
        else:
            prefix = item[0]
            body = item[1] if len(item) > 1 else ""
            col = item[2] if len(item) > 2 and item[2] is not None else default_color
            sz = item[3] if len(item) > 3 and item[3] is not None else default_size
            if prefix:
                r1 = p.add_run()
                r1.text = prefix
                r1.font.name = FONT_CN
                r1.font.size = Pt(sz)
                r1.font.bold = True
                r1.font.color.rgb = col
            if body:
                r2 = p.add_run()
                r2.text = body
                r2.font.name = FONT_CN
                r2.font.size = Pt(sz)
                r2.font.bold = False
                r2.font.color.rgb = default_color
    return tb


def add_bottom_banner(slide, text, prefix="核心结论："):
    add_card(slide, 0.35, 6.55, 12.63, 0.50, fill_color=LIGHT_PURPLE, border_color=BORDER_PURPLE, radius=0.12, border_pt=1.0)
    add_textbox(slide, 0.50, 6.62, 12.35, 0.38, [(prefix, text, PURPLE, 12.5)], default_size=12.5, default_color=TEXT_DARK, line_spacing=1.05)


def add_section_pill(slide, section_label, fill_color=DARK_PURPLE):
    add_tag_bar(slide, 10.65, 0.18, 2.35, 0.38, section_label, fill_color=fill_color, text_color=WHITE, font_size=10.8)


def set_cell_border(cell, top=None, bottom=None, left=None, right=None):
    tcPr = cell._tc.get_or_add_tcPr()
    for side, spec in (("lnT", top), ("lnB", bottom), ("lnL", left), ("lnR", right)):
        existing = tcPr.find(f"{{http://schemas.openxmlformats.org/drawingml/2006/main}}{side}")
        if existing is not None:
            tcPr.remove(existing)
        ln = OxmlElement(f"a:{side}")
        if spec is None:
            noFill = OxmlElement("a:noFill")
            ln.append(noFill)
        else:
            width_pt, hex_rgb = spec
            ln.set("w", str(int(width_pt * 12700)))
            ln.set("cap", "flat")
            ln.set("cmpd", "sng")
            ln.set("algn", "ctr")
            solidFill = OxmlElement("a:solidFill")
            srgbClr = OxmlElement("a:srgbClr")
            srgbClr.set("val", hex_rgb)
            solidFill.append(srgbClr)
            ln.append(solidFill)
        tcPr.append(ln)


def format_cell_text(cell, text, font_size=10.5, bold=False, color=TEXT_DARK, align=PP_ALIGN.CENTER, bg=None):
    if bg is not None:
        cell.fill.solid()
        cell.fill.fore_color.rgb = bg
    cell.vertical_anchor = MSO_ANCHOR.MIDDLE
    cell.margin_left = Inches(0.04)
    cell.margin_right = Inches(0.04)
    cell.margin_top = Inches(0.02)
    cell.margin_bottom = Inches(0.02)
    tf = cell.text_frame
    tf.word_wrap = True
    p = tf.paragraphs[0]
    p.alignment = align
    r = p.add_run()
    r.text = str(text)
    r.font.name = FONT_CN
    r.font.size = Pt(font_size)
    r.font.bold = bold
    r.font.color.rgb = color


def style_table(table, col_widths, headers, rows, header_bg=PURPLE, font_size=11.0, highlight_rows=None):
    highlight_rows = highlight_rows or set()
    for i, w in enumerate(col_widths):
        table.columns[i].width = Inches(w)
    for c_idx, h_text in enumerate(headers):
        cell = table.cell(0, c_idx)
        format_cell_text(cell, h_text, font_size=font_size, bold=True, color=WHITE, align=PP_ALIGN.CENTER, bg=header_bg)
        set_cell_border(cell, top=(1.2, "551A64"), bottom=(1.0, "551A64"), left=None, right=None)
    n_rows = len(rows)
    for r_idx, row_vals in enumerate(rows, 1):
        is_hl = (r_idx - 1) in highlight_rows
        bg = LIGHT_PURPLE if is_hl else (WHITE if r_idx % 2 == 1 else BG_LIGHT)
        b_bot = (1.2, "551A64") if r_idx == n_rows else (0.5, "DCE0E6")
        for c_idx, val in enumerate(row_vals):
            cell = table.cell(r_idx, c_idx)
            format_cell_text(
                cell, val,
                font_size=font_size - 0.5,
                bold=is_hl or (c_idx == 0),
                color=PURPLE if (is_hl and c_idx == 0) else TEXT_DARK,
                align=PP_ALIGN.CENTER if c_idx > 0 else PP_ALIGN.LEFT,
                bg=bg,
            )
            set_cell_border(cell, top=None, bottom=b_bot, left=None, right=None)


def build_deck():
    prs = Presentation(TEMPLATE_PATH)

    # =========================================================================
    # SLIDE 1: 封面页 (10s)
    # =========================================================================
    s1 = prs.slides[0]
    for sh in s1.shapes:
        if sh.has_text_frame:
            for p in sh.text_frame.paragraphs:
                for r in p.runs:
                    if "集成电路学学院" in r.text:
                        r.text = r.text.replace("集成电路学学院", "集成电路学院")
    set_notes(
        s1,
        "【第 1 页｜约 10 秒】\n"
        "各位老师好！我是集电卓工研 4 班的宋晓有，导师是何虎老师，联培企业为华为。"
        "今天我中期答辩的题目是《面向 LLM 量化的多精度硬件架构设计与算力配比研究》。"
    )

    # =========================================================================
    # SLIDE 2: 目录页 (10s)
    # =========================================================================
    s2 = prs.slides[1]
    for sh in s2.shapes:
        if sh.has_text_frame and "研究背景" in sh.text_frame.text:
            tf = sh.text_frame
            tf.clear()
            toc_items = [
                ("一、研究背景与现状", [
                    "大模型低精度趋势与 AI 芯片算力配比分化",
                    "微架构与系统建模研究空白及两步走技术路线",
                ]),
                ("二、多精度可扩展点积微架构与 N12 评估", [
                    "支持 11 种精度的高复用 Lane-Group-DP 基线（1:2:4）",
                    "积木式低精度扩展（11 种配比）与 12 nm 实测 PPA",
                ]),
                ("三、芯片-模型联合算力配比建模与选型", [
                    "Throughput-Ratio DSE 联合建模框架与硬件约束筛选",
                    "双模型 P0–P5 精度迁移分析与算力配比选型依据",
                ]),
                ("四、后续规划与阶段性成果", [
                    "DP 低功耗深化、Prefill 建模完善、专利论文与参考文献",
                ]),
            ]
            for idx, (sec, subs) in enumerate(toc_items):
                p1 = tf.paragraphs[0] if idx == 0 else tf.add_paragraph()
                p1.level = 0
                p1.space_before = Pt(12 if idx > 0 else 2)
                p1.space_after = Pt(3)
                r1 = p1.add_run()
                r1.text = sec
                r1.font.name = FONT_CN
                r1.font.size = Pt(24)
                r1.font.bold = True
                r1.font.color.rgb = PURPLE
                for sub in subs:
                    p2 = tf.add_paragraph()
                    p2.level = 2
                    p2.space_after = Pt(3)
                    r2 = p2.add_run()
                    r2.text = sub
                    r2.font.name = FONT_CN
                    r2.font.size = Pt(14.5)
                    r2.font.bold = False
                    r2.font.color.rgb = TEXT_GRAY
    set_notes(
        s2,
        "【第 2 页｜约 10 秒】\n"
        "下面我将从研究背景与现状、支持 11 种精度的可扩展点积微架构、芯片-模型联合算力配比建模分析，以及后续规划四个部分展开汇报。"
    )

    for _ in range(5):
        remove_slide(prs, 2)

    layout_title_only = prs.slide_layouts[6]
    layout_cover = prs.slide_layouts[0]

    # =========================================================================
    # SLIDE 3: 一、研究背景与意义 (45s)
    # =========================================================================
    s3 = prs.slides.add_slide(layout_title_only)
    set_slide_title(s3, "研究背景：大模型低精度趋势与 AI 芯片算力配比分化")
    add_section_pill(s3, "一、研究背景与现状")

    add_card(s3, 0.35, 0.95, 6.08, 5.45, fill_color=WHITE, border_color=BORDER_GRAY)
    add_tag_bar(s3, 0.50, 1.08, 3.60, 0.36, "大模型演进与多精度计算需求", fill_color=PURPLE, font_size=12.0)
    add_picture_fit(s3, os.path.join(MEDIA_DIR, "image3.png"), 0.48, 1.52, 5.82, 2.95)
    add_textbox(s3, 0.52, 4.56, 5.74, 1.72, [
        ("• 快速迭代、万亿规模：", "大模型每 3~5 个月更迭，低精度量化成为缓解显存与计算瓶颈的主流手段。"),
        ("• 多精度长期共存：", "Attention 等敏感算子仍依赖高精度，FFN/投影等主体向 FP8/FP4 演进。"),
    ], default_size=12.2, line_spacing=1.24)

    add_card(s3, 6.63, 0.95, 6.35, 5.45, fill_color=WHITE, border_color=BORDER_GRAY)
    add_tag_bar(s3, 6.78, 1.08, 5.05, 0.36, "主流 AI 芯片张量算力配比分化（打破 1:2:4）[4]", fill_color=ACCENT_ORANGE, font_size=11.6)

    t_v = s3.shapes.add_table(10, 6, Inches(6.78), Inches(1.52), Inches(6.05), Inches(2.82)).table
    v_widths = [0.86, 1.42, 0.85, 0.92, 0.92, 1.08]
    v_headers = ["厂商", "产品", "BF16", "MXFP8", "MXFP4", "配比"]
    v_rows = [
        ["NVIDIA", "B200 SXM", "2.250", "4.500", "9.000", "1:2:4"],
        ["NVIDIA", "B300 SXM", "2.250", "4.500", "13.500", "1:2:6"],
        ["NVIDIA", "Rubin GPU", "4.000", "17.500", "35.000", "≈1:4:8"],
        ["AMD", "MI355X", "2.517", "5.033", "10.066", "1:2:4"],
        ["AMD", "MI455X", "5.033", "20.133", "40.265", "1:4:8"],
        ["AWS", "Trainium2", "0.667", "1.299", "-", "1:2:0"],
        ["AWS", "Trainium3", "0.671", "2.517", "2.517", "1:4:4"],
        ["Huawei", "Ascend 950PR", "0.432", "0.865", "1.730", "1:2:4"],
        ["Huawei", "Ascend 960PR†", "1.000", "2.000", "8.000", "1:2:8"],
    ]
    style_table(t_v, v_widths, v_headers, v_rows, header_bg=DARK_PURPLE, font_size=9.8, highlight_rows={1, 2, 4, 6, 8})
    t_v.cell(1, 0).merge(t_v.cell(3, 0))
    t_v.cell(4, 0).merge(t_v.cell(5, 0))
    t_v.cell(6, 0).merge(t_v.cell(7, 0))
    t_v.cell(8, 0).merge(t_v.cell(9, 0))
    for r_m, v_name in [(1, "NVIDIA"), (4, "AMD"), (6, "AWS"), (8, "Huawei")]:
        c = t_v.cell(r_m, 0)
        c.text_frame.clear()
        format_cell_text(c, v_name, font_size=9.5, bold=True, color=DARK_PURPLE, align=PP_ALIGN.CENTER, bg=BG_LIGHT)
        set_cell_border(c, top=(0.6, "DCE0E6"), bottom=(1.0 if r_m == 8 else 0.6, "551A64" if r_m == 8 else "DCE0E6"))
    for r_hl in [2, 3, 5, 7, 9]:
        c_ratio = t_v.cell(r_hl, 5)
        for r in c_ratio.text_frame.paragraphs[0].runs:
            r.font.color.rgb = ACCENT_ORANGE
            r.font.bold = True

    add_textbox(s3, 6.78, 4.36, 6.05, 0.22, [("注：稠密矩阵峰值(PFLOP/s)，按 BF16 归一化；† 表示公开路线图目标。", "", TEXT_MUTED, 8.6)])
    add_textbox(s3, 6.80, 4.62, 6.02, 1.66, [
        ("• 1~3 年周期错配、配比尚未收敛：", "打破 1:2:4 后，各家在 1:2:6、1:2:8、1:4:4、1:4:8 间显著分化。", ACCENT_ORANGE),
        ("• 核心问题：", "固定面积与功耗约束下，扩充低精度付出多少代价？面向具体大模型业务应如何选定配比？", PURPLE),
    ], default_size=12.0, line_spacing=1.22)

    add_bottom_banner(s3, "基于真实电路成本约束与大模型负载特征，建立面向低精度演进的算力配比成本-收益联合分析框架。", "核心动机：")
    set_notes(
        s3,
        "【第 3 页｜约 45 秒】\n"
        "当前大语言模型以 3 到 5 个月的速度快速迭代，参数迈向万亿级。低精度量化已成为缓解存储与计算压力的主流手段，"
        "但模型内部不同算子对精度敏感度各异，硬件必须同时支持多精度混合计算。\n\n"
        "与此同时，AI 芯片迭代周期长达 1 到 3 年，设计时必须前瞻性地押注低精度趋势。从右表可以看到，各家厂商正纷纷打破传统的 1:2:4 配比，"
        "向 1:2:6、1:2:8、1:4:4、1:4:8 等方向分化，工业界至今尚未收敛。\n\n"
        "因此，本课题的核心就是：基于真实电路 PPA 成本约束，结合典型大模型负载与低精度演进趋势，搭建一套芯片-模型联合算力配比分析框架。"
    )

    # =========================================================================
    # SLIDE 4: 研究现状、双重空白与技术路线 (45s)
    # =========================================================================
    s4 = prs.slides.add_slide(layout_title_only)
    set_slide_title(s4, "研究现状：微架构与系统建模的双重空白及技术路线")
    add_section_pill(s4, "一、研究背景与现状")

    # Top-Left: Hardware Entry Point (Cube / Tensor Core -> DP)
    add_card(s4, 0.35, 0.95, 7.68, 1.56, fill_color=LIGHT_BLUE, border_color=ACCENT_BLUE, radius=0.06, border_pt=1.1)
    add_tag_bar(s4, 0.48, 1.03, 7.42, 0.28, "1. 硬件切入点：主流张量计算单元均以多维点积单元 (DP) 为基石构建二维阵列", fill_color=ACCENT_BLUE, font_size=10.6)
    add_picture_fit(s4, os.path.join(MEDIA_DIR, "image10.png"), 0.52, 1.37, 1.00, 0.84)
    add_picture_fit(s4, os.path.join(MEDIA_DIR, "image11.png"), 1.62, 1.39, 1.24, 0.80)
    add_textbox(s4, 0.48, 2.23, 1.08, 0.22, [("昇腾 Cube", "", TEXT_GRAY, 8.6)], align=PP_ALIGN.CENTER)
    add_textbox(s4, 1.56, 2.23, 1.36, 0.22, [("NVIDIA Tensor Core", "", TEXT_GRAY, 8.6)], align=PP_ALIGN.CENTER)
    add_textbox(s4, 3.00, 1.36, 4.90, 1.08, [
        ("• 以 DP 撬动全局配比：", "完整实现多种配比的整芯片工程过于庞大；调控单 DP 内的低精度规约维 K，即可等效表征张量阵列的算力配比变化与核心电路代价。", TEXT_DARK),
    ], default_size=10.4, line_spacing=1.20)

    # Middle-Left: Related DP Work Feature Comparison Table (11 formats!)
    add_card(s4, 0.35, 2.61, 7.68, 3.79, fill_color=WHITE, border_color=BORDER_GRAY)
    add_tag_bar(s4, 0.48, 2.70, 7.42, 0.30, "2. 学术界点积单元特性对比：格式支持不足且仍局限于传统 1:2:4 配比", fill_color=PURPLE, font_size=10.6)

    t_rw = s4.shapes.add_table(5, 11, Inches(0.46), Inches(3.08), Inches(7.46), Inches(2.14)).table
    rw_widths = [1.34, 0.56, 0.56, 0.56, 0.64, 0.64, 0.64, 0.58, 0.62, 0.56, 0.76]
    rw_headers = ["Design", "TF32", "FP16", "BF16", "MX\nFP8*", "MX\nFP6*", "MX\nFP4", "INT8", "NV\nFP4", "HiF4", "Multi\nRatio"]
    rw_rows = [
        ["Ten-Four [6]",   "✓", "✓", "✓", "✓", "×", "×", "✓", "×", "×", "×"],
        ["MiniFloats [8]", "×", "✓", "✓", "△", "×", "×", "×", "×", "×", "×"],
        ["TransDot [7]†",  "×", "✓", "×", "△", "×", "△", "×", "×", "×", "×"],
        ["Our designs",    "✓", "✓", "✓", "✓", "✓", "✓", "✓", "✓", "✓", "✓"],
    ]
    style_table(t_rw, rw_widths, rw_headers, rw_rows, header_bg=DARK_PURPLE, font_size=9.2, highlight_rows={3})
    for ri in range(1, 5):
        for ci in range(1, 11):
            cell = t_rw.cell(ri, ci)
            txt = cell.text_frame.text.strip()
            for r in cell.text_frame.paragraphs[0].runs:
                if ri == 4:
                    r.font.color.rgb = PURPLE
                    r.font.bold = True
                elif txt == "✓":
                    r.font.color.rgb = ACCENT_GREEN
                    r.font.bold = True
                elif txt == "△":
                    r.font.color.rgb = ACCENT_ORANGE
                    r.font.bold = True
                else:
                    r.font.color.rgb = TEXT_MUTED

    add_textbox(s4, 0.48, 5.28, 7.42, 1.04, [
        ("注：", "* MXFP8 (E4M3/E5M2) 与 MXFP6 (E3M2/E2M3) 各含 2 种，本文共支持 11 种精度格式。△ 仅支持元素算术，未集成微缩放；† TransDot 另支持 FP32。", TEXT_MUTED, 8.6),
        ("• 硬件空白：", "现有工作未完整支持微缩放低精度，且均固定传统 1:2:4，缺乏非对称配比的电路实现与真实成本分析。", ACCENT_ORANGE, 9.6),
    ], default_size=9.2, line_spacing=1.15)

    # Right: System Modeling Gap (LLMCompass) + Two-Step Roadmap
    add_card(s4, 8.22, 0.95, 4.76, 5.45, fill_color=BG_LIGHT, border_color=BORDER_PURPLE, border_pt=1.2)
    add_tag_bar(s4, 8.37, 1.06, 4.46, 0.34, "3. 系统建模现状空白与本课题路线", fill_color=DARK_PURPLE, font_size=11.4)

    add_card(s4, 8.37, 1.50, 4.46, 1.58, fill_color=LIGHT_ORANGE, border_color=ACCENT_ORANGE, radius=0.06, border_pt=1.1)
    add_textbox(s4, 8.48, 1.56, 4.24, 1.46, [
        ("现有联合建模工具的不足（以 LLMCompass 为例）", "", ACCENT_ORANGE, 10.4),
        ("• 格式受限：", "仅支持传统 FP16 / INT8，无法评估 MXFP8/FP4 等新型微缩放低精度演进。", TEXT_DARK, 9.5),
        ("• 成本粗糙：", "面积仅按浮点乘法器位宽对应晶体管数粗略估算，缺乏真实微架构综合 PPA 与算力配比建模。", TEXT_DARK, 9.5),
    ], line_spacing=1.16)

    add_card(s4, 8.37, 3.20, 4.46, 1.48, fill_color=LIGHT_PURPLE, border_color=PURPLE, radius=0.06, border_pt=1.1)
    add_textbox(s4, 8.48, 3.26, 4.24, 1.36, [
        ("Step 1：全格式可扩展 DP 微架构与实测 PPA", "", PURPLE, 10.6),
        ("• 提出三层高复用基线（11 种精度），沿 K 维积木式扩展构造 11 种配比，获取 12 nm 真实综合面积与门级功耗。", "", TEXT_DARK, 9.6),
    ], line_spacing=1.18)

    add_card(s4, 8.37, 4.80, 4.46, 1.48, fill_color=LIGHT_GREEN, border_color=ACCENT_GREEN, radius=0.06, border_pt=1.1)
    add_textbox(s4, 8.48, 4.86, 4.24, 1.36, [
        ("Step 2：真实 PPA 驱动的芯片-模型联合建模", "", ACCENT_GREEN, 10.6),
        ("• 建立等面积等功耗有效算力模型与 Prefill 精度迁移仿真，定量回答面向具体业务场景的算力配比选型问题。", "", TEXT_DARK, 9.6),
    ], line_spacing=1.18)

    add_bottom_banner(s4, "补齐学术界“微缩放多配比真实 PPA”与“细粒度算力配比系统建模”双重空白，形成硬件到模型的闭环分析。")
    set_notes(
        s4,
        "【第 4 页｜约 45 秒】\n"
        "完整实现多种配比的整芯片系统工程极其庞大，但英伟达与华为的张量单元均以多维点积单元（DP）构成二维阵列，因此我们以点积单元作为切入点。\n\n"
        "调研发现当前存在双重空白：第一，在硬件微架构侧，如左下表所示，Ten-Four、MiniFloats、TransDot 等工作对新型微缩放格式支持不足，"
        "且仍按传统 1:2:4 配比设计，缺乏非对称算力配比的电路实现与真实成本分析；\n"
        "第二，在系统建模侧，以 LLMCompass 为代表的芯片-模型联合建模框架仅支持 FP16 和 INT8，且硬件面积仅凭乘法器位宽对应的晶体管数粗略估算，"
        "过于粗糙，更未针对算力配比展开建模。\n\n"
        "因此我们将课题分为两步：第一步设计支持 11 种精度的可扩展点积微架构，实测 11 种配比的 12 nm 真实 PPA；"
        "第二步以真实 PPA 为底座，搭建面向 Prefill 场景的算力配比联合建模框架。"
    )

    # =========================================================================
    # SLIDE 5: 二、基线微架构 1:2:4 (Lane-Group-DP, 11 种精度) (45s)
    # =========================================================================
    s5 = prs.slides.add_slide(layout_title_only)
    set_slide_title(s5, "多精度基线微架构：支持 11 种精度的 Lane-Group-DP 三层设计")
    add_section_pill(s5, "二、微架构与 N12 评估")

    add_card(s5, 0.35, 0.95, 5.55, 5.45, fill_color=WHITE, border_color=BORDER_GRAY)
    add_picture_fit(s5, FIG_DP_ARCH, 0.45, 1.00, 5.35, 5.35)

    add_card(s5, 6.08, 0.95, 6.90, 5.45, fill_color=WHITE, border_color=BORDER_GRAY)
    add_tag_bar(s5, 6.24, 1.08, 6.58, 0.38, "基线 1:2:4 (T8H16Q32E64，8 级流水，II=1) 三层解耦设计", fill_color=PURPLE, font_size=12.4)

    layers = [
        ("① Lane 层：11 种精度电路深度复用", PURPLE, LIGHT_PURPLE,
         "• 支持 TF32/FP16/BF16、MXFP8(E4M3/E5M2)、MXFP6(E3M2/E2M3)、INT8、MXFP4/NVFP4/HiF4 共 11 种精度；拆分复用乘法器与移位树，乘法器资源降低 9%。"),
        ("② Group 层：微缩放融合与统一扩展接口", ACCENT_GREEN, LIGHT_GREEN,
         "• 原生融合 MXFP、NVFP4 与 HiF4 多级微缩放因子；对外统一输出接口与精度格式，为后续插拔式扩展低精度算力留出标准插槽。"),
        ("③ DP 后端：分层对齐解耦，免重构扩展", ACCENT_ORANGE, LIGHT_ORANGE,
         "• 将局部点积与全局累加解耦，支持在 Group 层增减低精度单元而共用后端累加、规格化与 FP32 舍入模块。"),
    ]
    yc = 1.60
    for title, col, bg, body in layers:
        add_card(s5, 6.24, yc, 6.58, 1.12, fill_color=bg, border_color=col, radius=0.06)
        add_textbox(s5, 6.38, yc + 0.06, 6.30, 0.28, [(title, "", col, 12.0)])
        add_textbox(s5, 6.38, yc + 0.36, 6.30, 0.72, [body], default_size=10.6, line_spacing=1.18)
        yc += 1.22

    add_card(s5, 6.24, 5.28, 6.58, 0.98, fill_color=LIGHT_BLUE, border_color=ACCENT_BLUE, radius=0.06, border_pt=1.1)
    add_textbox(s5, 6.38, 5.34, 6.30, 0.86, [
        ("关键标定指标（详细扫描与同类对比见备用页 B2）：", "", ACCENT_BLUE, 11.2),
        ("• 精度对标 B200：", "MPFR 真值下 MXFP8/4 保留 25–26 bit 小数对齐，ULP<1 占比不低于 B200。", TEXT_DARK, 10.4),
        ("• 并行度与 PPA：", "BF16 选定 K=16 面效甜点；12 nm 下面效与能效达同类工作 3–4×。", TEXT_DARK, 10.4),
    ], default_size=10.4, line_spacing=1.16)

    add_bottom_banner(s5, "Lane-Group-DP 三层架构以统一接口兼顾 11 种精度高复用与多配比低侵入扩展，12 nm 下达同类工作 3–4× 面效与能效。")
    set_notes(
        s5,
        "【第 5 页｜约 45 秒】\n"
        "首先，针对传统 1:2:4 基线，我们提出了一种高复用、可扩展的 Lane-Group-DP 三层点积微架构，"
        "完整支持包括 MXFP8 两种、MXFP6 两种以及 NVFP4、HiF4 在内的 11 种数值精度格式。\n\n"
        "在 Lane 层，我们深度复用乘法器与加法树，相比已有复用方案降低了 9% 的乘法器资源；"
        "在 Group 层，融合多级微缩放因子并统一输出接口，为后续算力扩展留出标准插槽；"
        "在 DP 层，将后端累加与前端解耦，避免修改配比时重构全局移位树。\n\n"
        "此外，我们以 MPFR 为真值、B200 为精度标尺标定了 25 到 26 位对齐精度，并选定 K=16 为面效甜点。"
        "在 12 nm 工艺下，基线面效与能效达到同类工作的 3 到 4 倍（详细扫描与对比在备用页 B2）。"
    )

    # =========================================================================
    # SLIDE 6: 积木式可扩展架构：以 1:4:8 为例示意拼接与 11 种配比构成 (35s)
    # =========================================================================
    s6 = prs.slides.add_slide(layout_title_only)
    set_slide_title(s6, "积木式可扩展架构：以 1:4:8 为例的低精度拼接与 11 配比构造")
    add_section_pill(s6, "二、微架构与 N12 评估")

    # Left: BIG, crystal-clear 1:4:8 composable architecture diagram
    add_card(s6, 0.35, 0.95, 6.25, 5.45, fill_color=WHITE, border_color=BORDER_PURPLE, border_pt=1.2)
    add_tag_bar(s6, 0.48, 1.04, 5.99, 0.32, "拼接示例：1:4:8 (T8H16Q64E128) = 4×基础组 + 4×Q8E16 复用组", fill_color=PURPLE, font_size=10.8)
    add_picture_fit(s6, FIG_DP_148, 0.44, 1.40, 6.07, 4.94)

    # Right-Top: Concise modular assembly guide
    add_card(s6, 6.78, 0.95, 6.20, 1.38, fill_color=LIGHT_BLUE, border_color=ACCENT_BLUE, radius=0.06, border_pt=1.1)
    add_textbox(s6, 6.90, 1.01, 5.96, 1.26, [
        ("三类轻量扩展组（裁除高精度冗余，保持统一 Group 接口）", "", ACCENT_BLUE, 10.6),
        ("• E16 专用组（纯 FP4）：", "仅留 4×4 乘加与多级缩放 → 拼接 1:2:6 / 8 / 12 / 16。", TEXT_DARK, 9.6),
        ("• Q8 专用组（纯 FP8/6）：", "裁剪 FP4 路径，专提 FP8 → 拼接 1:4:4 / 1:6:4 / 1:8:4。", TEXT_DARK, 9.6),
        ("• Q8E16 复用组（FP8+FP4）：", "如左图所示，与 4 个基础组共用 S6/S7 压缩树与唯一 CPA → 拼接 1:4:8 / 1:6:12 / 1:8:16。", TEXT_DARK, 9.6),
    ], line_spacing=1.15)

    # Right-Bottom: Compact 11-ratio modular assembly table
    add_card(s6, 6.78, 2.43, 6.20, 3.97, fill_color=WHITE, border_color=BORDER_GRAY)
    add_tag_bar(s6, 6.90, 2.51, 5.96, 0.30, "11 种算力配比模块化拼接配置表（均保留 4 个基础组）", fill_color=DARK_PURPLE, font_size=10.6)

    t_asm = s6.shapes.add_table(12, 5, Inches(6.90), Inches(2.87), Inches(5.96), Inches(3.44)).table
    asm_widths = [1.14, 1.42, 1.08, 1.08, 1.24]
    asm_headers = ["H:Q:E", "T2H4Q8E16 (Base)", "Q8 Group", "E16 Group", "Q8E16 Group"]
    asm_rows = [
        ["1:2:4",  "4", "0",  "0",  "0"],
        ["1:2:6",  "4", "0",  "2",  "0"],
        ["1:2:8",  "4", "0",  "4",  "0"],
        ["1:2:12", "4", "0",  "8",  "0"],
        ["1:2:16", "4", "0",  "12", "0"],
        ["1:4:4",  "4", "4",  "0",  "0"],
        ["1:6:4",  "4", "8",  "0",  "0"],
        ["1:8:4",  "4", "12", "0",  "0"],
        ["1:4:8",  "4", "0",  "0",  "4"],
        ["1:6:12", "4", "0",  "0",  "8"],
        ["1:8:16", "4", "0",  "0",  "12"],
    ]
    style_table(t_asm, asm_widths, asm_headers, asm_rows, header_bg=PURPLE, font_size=9.0, highlight_rows={0, 1, 2, 5, 8})
    t_asm.rows[0].height = Inches(0.32)
    for ri in range(1, 12):
        t_asm.rows[ri].height = Inches(0.28)

    add_bottom_banner(s6, "以 4 个基础组为底座、沿规约维 K 挂接 2~12 个专用低精度组并共用唯一 CPA 后端，一套架构无缝生成全部 11 种配比。")
    set_notes(
        s6,
        "【第 6 页｜约 35 秒】\n"
        "在基线 1:2:4 之上，为了以最小硬件代价改变算力配比，我们保持 Group 接口一致，裁掉高精度冗余逻辑，定制了 E16 纯 FP4、Q8 纯 FP8 以及 Q8E16 复用三类轻量扩展组。\n\n"
        "以左侧 1:4:8 架构为例：我们在 4 个基础组旁并列挂载 4 个 Q8E16 扩展组，前端各组并行输出，后端通过自适应双向移位器、平衡压缩树和唯一 CPA 统一汇聚，空闲支路经时钟门控隔离。\n\n"
        "按右表的积木式组合，沿规约维 K 挂接不同类型和数量的扩展组，一套架构即可无缝构造出从 1:2:4 到 1:8:16 共 11 种算力配比设计。"
    )

    # =========================================================================
    # SLIDE 7: 12 nm 实测单 DP 面积与功耗代价 (45s) — 4 KPI Cards incl. 1:2:6!
    # =========================================================================
    s7 = prs.slides.add_slide(layout_title_only)
    set_slide_title(s7, "12 nm 实测 PPA：单扩 FP4 面效/能效最优，扩 FP8 功耗成瓶颈")
    add_section_pill(s7, "二、微架构与 N12 评估")

    add_card(s7, 0.35, 0.94, 12.63, 0.46, fill_color=BG_LIGHT, border_color=BORDER_GRAY, radius=0.10)
    add_textbox(s7, 0.50, 0.99, 12.35, 0.34, [
        ("同工况实测条件：", "N12 TT / 0.70 V / 85 °C / 1.00 GHz / ICG 开启，Design Compiler 综合面积 + 门级真实负载 SAIF 功耗。", PURPLE, 11.2)
    ])

    add_card(s7, 0.35, 1.48, 12.63, 3.66, fill_color=WHITE, border_color=BORDER_PURPLE, border_pt=1.2)
    add_picture_fit(s7, FIG_11_RATIOS, 0.48, 1.53, 12.38, 3.56)

    # 4 crisp KPI cards covering 1:2:6, 1:2:8, 1:4:4, 1:4:8
    kpis = [
        ("1:2:6（1.5× FP4｜B300）", "+17.1% 面积 / +28.7% FP4功耗", "FP4 面效 +28.1%｜能效 +16.6%\n高精度功耗几乎零增长 (+1.6%)", PURPLE, LIGHT_PURPLE),
        ("1:2:8（2× FP4｜960PR）", "+32.7% 面积 / +54.8% FP4功耗", "FP4 面效 +50.7%｜能效 +29.2%\n面效与能效杠杆最为出色", ACCENT_ORANGE, LIGHT_ORANGE),
        ("1:4:4（2× FP8｜Trainium3）", "+45.3% 面积 / +74.4% FP8功耗", "FP8 面效 +37.7%｜能效 +14.7%\nFP8 功耗增速显著高于面积", DARK_PURPLE, LIGHT_PURPLE),
        ("1:4:8（双 2×｜Rubin/MI455）", "+67.7% 面积 / +82.2% FP8功耗", "FP4 功耗 +78.7%；4× FP8 达 46.2 mW\n(3.32×)，功耗成为宽配比首要瓶颈", ACCENT_BLUE, LIGHT_BLUE),
    ]
    xk = 0.35
    cw = 3.04
    gap = 0.156
    for kt, km, kd, col, bg in kpis:
        add_card(s7, xk, 5.24, cw, 1.22, fill_color=bg, border_color=col, radius=0.08, border_pt=1.2)
        add_textbox(s7, xk + 0.06, 5.29, cw - 0.12, 0.26, [(kt, "", col, 9.8)], align=PP_ALIGN.CENTER)
        add_textbox(s7, xk + 0.06, 5.56, cw - 0.12, 0.26, [(km, "", TEXT_DARK, 9.8)], align=PP_ALIGN.CENTER)
        add_textbox(s7, xk + 0.06, 5.84, cw - 0.12, 0.54, [kd], default_size=8.8, default_color=TEXT_GRAY, align=PP_ALIGN.CENTER, line_spacing=1.14)
        xk += cw + gap

    add_bottom_banner(s7, "① 单扩 FP4 面效/能效最优；② 扩 FP8 功耗增速远超面积（4× 达 3.32×），构成芯片功耗墙主因；③ 门控有效隔离空闲高精度。")
    set_notes(
        s7,
        "【第 7 页｜约 45 秒】\n"
        "我们在 12 nm、1 GHz 同工况下，对全部 11 种点积单元完成了综合与真实负载门级功耗评估，提炼出三条电路级核心洞察：\n\n"
        "第一，仅扩展 FP4 具有极佳的面效与能效杠杆：1:2:6 以 17.1% 面积和 28.7% 功耗换取 1.5 倍 FP4 算力；"
        "1:2:8 仅付出 32.7% 面积和 54.8% FP4 功耗即可实现 FP4 翻倍，面效提升 50.7%。\n\n"
        "第二，扩展 FP8 时功耗迅速成为主要瓶颈：同为算力翻倍，1:4:4 需 45.3% 面积与高达 74.4% 的 FP8 功耗；"
        "1:4:8 面积增 67.7%、FP8 功耗增 82.2%；4 倍 FP8 更飙升至 46.2 mW（3.32 倍），远高于同倍数 FP4。\n\n"
        "第三，得益于时钟门控隔离，扩展低精度对空闲的高精度模式几乎零功耗惩罚。"
    )

    # =========================================================================
    # SLIDE 8: 三、芯片-模型联合建模框架总览 (35s) — New Diagram + I/O Description!
    # =========================================================================
    s8 = prs.slides.add_slide(layout_title_only)
    set_slide_title(s8, "芯片-模型联合建模框架：Throughput-Ratio DSE 总体架构")
    add_section_pill(s8, "三、软硬件联合建模")

    # Left: User's crisp new Throughput-Ratio DSE diagram
    add_card(s8, 0.35, 0.95, 7.85, 5.45, fill_color=WHITE, border_color=BORDER_PURPLE, border_pt=1.2)
    add_tag_bar(s8, 0.48, 1.06, 7.59, 0.34, "Throughput-Ratio DSE 软硬件联合建模框架架构图", fill_color=PURPLE, font_size=11.4)
    add_picture_fit(s8, FIG_DSE_ARCH, 0.48, 1.50, 7.59, 4.76)

    # Right: Structured Input / Core Modeling / Output description
    add_card(s8, 8.38, 0.95, 4.60, 5.45, fill_color=BG_LIGHT, border_color=BORDER_GRAY, border_pt=1.1)
    add_tag_bar(s8, 8.51, 1.06, 4.34, 0.34, "框架输入、核心机制与输出说明", fill_color=DARK_PURPLE, font_size=11.2)

    io_cards = [
        ("1. 双侧输入（真实硬件 + 真实业务）", ACCENT_BLUE, LIGHT_BLUE,
         "• 硬件侧：12 nm 实测 11 配比 DP PPA + 芯片阵列规模及面积/功耗占比约束 (α, γ)。\n• 负载侧：代表大模型核心 GEMM 描述 + 2,047 条真实 Agent Prefill Trace (1K–1M)。"),
        ("2. 内部双层联合建模机制", PURPLE, LIGHT_PURPLE,
         "• 硬件有效算力模型：在等面积、等功耗约束下求解真实核数与有效三精度算力，筛除硬件低效配比。\n• 负载性能评估器：按 P0–P5 精度迁移统计三精度 FLOPs，与有效算力耦合求期望执行耗时。"),
        ("3. 面向架构师的两类输出", ACCENT_GREEN, LIGHT_GREEN,
         "• Chip Throughput Report：纸面算力 vs. 约束后真实有效算力与暗硅分析。\n• Performance & Ratio Selection：多场景加速比演进与面向不同定位的配比选型建议。"),
    ]
    yio = 1.52
    for ititle, icol, ibg, ibody in io_cards:
        add_card(s8, 8.51, yio, 4.34, 1.52, fill_color=ibg, border_color=icol, radius=0.06, border_pt=1.0)
        add_textbox(s8, 8.62, yio + 0.06, 4.12, 0.28, [(ititle, "", icol, 10.6)])
        add_textbox(s8, 8.62, yio + 0.34, 4.12, 1.12, [ibody], default_size=9.4, line_spacing=1.16)
        yio += 1.62

    add_bottom_banner(s8, "聚焦算力密集的 Prefill 阶段，以真实 N12 综合 PPA 替代粗粒度估算，打通“DP 硬件代价 → 芯片有效算力 → 模型收益选型”闭环。")
    set_notes(
        s8,
        "【第 8 页｜约 35 秒】\n"
        "拿到单 DP 实测 PPA 后，我们搭建了如图所示的 Throughput-Ratio DSE 软硬件联合建模框架。\n\n"
        "左侧接收双侧真实输入：上方是真实 Agent Prefill 请求 Trace 与大模型核心 GEMM 描述，下方是 12 nm 实测多配比点积 PPA 与芯片级约束参数；\n"
        "中间由两大模块协同：下方面积-功耗约束算力模型负责把单 DP 代价折算为整芯片真实有效算力，上方性能模型结合 P0 到 P5 的精度迁移，"
        "将各精度计算量与芯片有效算力耦合评估；\n"
        "右侧直接输出芯片有效算力报告以及面向架构师的加速比与算力配比选型建议。"
    )

    # =========================================================================
    # SLIDE 9: 面积-功耗双约束下的芯片有效算力分析与候选筛选 (50s) — Formal Academic!
    # =========================================================================
    s9 = prs.slides.add_slide(layout_title_only)
    set_slide_title(s9, "硬件约束分析：等面积等功耗有效算力与超宽配比筛除")
    add_section_pill(s9, "三、软硬件联合建模")

    add_card(s9, 0.35, 0.95, 4.35, 5.45, fill_color=BG_LIGHT, border_color=BORDER_PURPLE, border_pt=1.2)
    add_tag_bar(s9, 0.48, 1.07, 4.09, 0.34, "对称核心级面积-功耗双约束模型", fill_color=DARK_PURPLE, font_size=11.4)

    add_card(s9, 0.48, 1.50, 4.09, 1.72, fill_color=WHITE, border_color=PURPLE, radius=0.06, border_pt=1.0)
    add_textbox(s9, 0.58, 1.56, 3.89, 1.60, [
        ("基线锚点：", "1:2:4（N₀=36 核，256 DP/核）；α=32.7%（面积占比），γ=65%（满载功耗占比），严格等面积等功耗。", TEXT_DARK, 9.6),
        ("• 面积限物理核：", "N_phys = ⌊ N₀ / (1 + α·(r − 1)) ⌋", PURPLE, 10.0),
        ("• 功耗限开启核：", "N_act = min(N_phys, ⌊ N₀ / (1 + γ·(q − 1)) ⌋)", ACCENT_ORANGE, 10.0),
        ("等效机制：", "核级关核（暗硅）等效真实芯片触发功耗墙时的 DVFS 降频降压。", TEXT_GRAY, 9.0),
    ], line_spacing=1.18)

    add_card(s9, 0.48, 3.34, 4.09, 1.38, fill_color=LIGHT_ORANGE, border_color=ACCENT_ORANGE, radius=0.06)
    add_textbox(s9, 0.58, 3.40, 3.89, 1.26, [
        ("硬件洞察 1：功耗墙对 FP8 远严于 FP4", "", ACCENT_ORANGE, 10.4),
        ("1:4:4 跑 FP8 暗硅 7 核（24/31），2× 标称仅实得 1.33×；而 1:2:8 零暗硅满开 32 核，FP4 实得 1.78×。", "", TEXT_DARK, 9.7),
    ], line_spacing=1.18)

    add_card(s9, 0.48, 4.84, 4.09, 1.44, fill_color=LIGHT_PURPLE, border_color=PURPLE, radius=0.06)
    add_textbox(s9, 0.58, 4.90, 3.89, 1.32, [
        ("硬件洞察 2：为何舍弃 3×/4× 超宽配比？", "", PURPLE, 10.4),
        ("5 种超宽配比触发 29%~42% 暗硅、BF16 跌破 80%（最低 0.58×）且单步增益 <15%（1:2:16 仅 +7.4%）；故硬件侧筛留 6 种有效候选。", "", TEXT_DARK, 9.5),
    ], line_spacing=1.16)

    add_card(s9, 4.88, 0.95, 8.10, 5.45, fill_color=WHITE, border_color=BORDER_PURPLE, border_pt=1.2)
    add_tag_bar(s9, 5.02, 1.07, 7.82, 0.34, "11 种配比芯片级有效核数与真实有效算力（虚线上方 6 种保留，下方 5 种筛除）", fill_color=PURPLE, font_size=10.8)
    add_picture_fit(s9, FIG_DSE_11TO6, 4.96, 1.48, 7.94, 4.82)

    add_bottom_banner(s9, "纯硬件约束分析表明：超过 3× 的激进配比被暗硅与边际递减双重锁死，从物理根源解释了工业界配比的克制选择。")
    set_notes(
        s9,
        "【第 9 页｜约 50 秒】\n"
        "首先从纯硬件视角分析等面积、等功耗约束下的芯片有效算力。我们以张量阵列占单核面积 32.7%、占满载功耗 65% 为基准，"
        "用总面积决定物理核数，并将真实芯片触发功耗墙时的 DVFS 降频降压等效建模为减少开启核数（暗硅）。\n\n"
        "由此凝练出两条纯硬件洞察：第一，功耗墙对 FP8 远严于 FP4——1:4:4 跑 FP8 被迫关闭 7 个核，2 倍标称仅实得 1.33 倍；"
        "而 1:2:8 零暗硅满开 32 核，FP4 有效算力高达 1.78 倍。\n"
        "第二，3 倍、4 倍超宽扩展存在严重边际收益塌陷：1:8:16 等 5 种配比不仅引发 29% 到 42% 的暗硅、导致 BF16 暴跌至 0.58 倍，"
        "而且从 1:2:12 升到 1:2:16 有效 FP4 仅微增 7.4%。\n\n"
        "因此，我们以 BF16 ≥ 80% 保底与低暗硅边际收益为准则，在硬件层舍弃 5 种低效超宽配比，保留 5 种工业界主流加上前瞻上限 1:2:12 进入负载评估；"
        "这也直接解释了为何工业界芯片配比普遍停留在 3 倍以内。"
    )

    # =========================================================================
    # SLIDE 10: 负载精度迁移定义与双模型计算量分布 (35s) — P0-P5 + FLOPs Mix!
    # =========================================================================
    s10 = prs.slides.add_slide(layout_title_only)
    set_slide_title(s10, "负载建模：P0–P5 精度迁移范式与双模型三精度计算量分布")
    add_section_pill(s10, "三、软硬件联合建模")

    # Top-Left: Workload & Trace setup
    add_card(s10, 0.35, 0.94, 4.75, 1.92, fill_color=BG_LIGHT, border_color=BORDER_PURPLE, radius=0.06, border_pt=1.1)
    add_tag_bar(s10, 0.47, 1.02, 4.51, 0.28, "真实 Prefill 负载与两类代表注意力架构", fill_color=DARK_PURPLE, font_size=10.4)
    add_textbox(s10, 0.47, 1.35, 4.51, 1.44, [
        ("• 真实上下文分布：", "采集 2,047 条 Agent 首次 Prefill 请求（1K–1M 共 11 档加权），消除单点序列长度偏差。"),
        ("• Full Attention 代表：", "Qwen3-32B（稠密全注意力，长上下文下 Attention Core 占总计算量 87.2%）。", ACCENT_ORANGE),
        ("• Sparse+SWA 代表：", "DeepSeek-V4.1-Flash（稀疏+滑窗 MoE，Attention Core 占比大幅压低至 8.1%）。", ACCENT_GREEN),
    ], default_size=9.3, line_spacing=1.16)

    # Top-Right: P0-P5 Monotonic Migration Table
    add_card(s10, 5.26, 0.94, 7.72, 1.92, fill_color=WHITE, border_color=BORDER_GRAY, radius=0.06)
    add_tag_bar(s10, 5.38, 1.02, 7.48, 0.28, "P0–P5 单调递进低精度迁移场景定义（模拟未来 1–3 年算法量化演进）", fill_color=PURPLE, font_size=10.4)
    tm = s10.shapes.add_table(7, 5, Inches(5.38), Inches(1.34), Inches(7.48), Inches(1.44)).table
    style_table(
        tm, [0.68, 1.32, 1.16, 1.16, 3.16],
        ["场景", "FFN / MoE", "Attn 投影", "Attn Core", "对应量化部署演进阶段"],
        [
            ["P0", "原生", "原生", "原生", "当前基线（模型官方原生发布精度）"],
            ["P1", "FP8",  "FP8",  "原生", "稳健混合精度：线性层全面 FP8，Attn 核保原生"],
            ["P2", "FP8",  "FP8",  "FP8",  "全模型主流 FP8 推理（含 FP8 注意力）"],
            ["P3", "FP4",  "FP8",  "FP8",  "混合 FP4 起步：耐量化的 FFN/MoE 率先下探 FP4"],
            ["P4", "FP4",  "FP4",  "FP8",  "全线性层 FP4 + 注意力 FP8（近期混合低精度终局）"],
            ["P5", "FP4",  "FP4",  "FP4",  "远期激进态：全模型核心 GEMM 全面进入 FP4"],
        ],
        header_bg=DARK_PURPLE, font_size=8.0, highlight_rows={3, 4},
    )
    tm.rows[0].height = Inches(0.24)
    for ri in range(1, 7):
        tm.rows[ri].height = Inches(0.20)

    # Bottom: Hero FLOPs Breakdown Figure (workload_precision_mix.png)
    add_card(s10, 0.35, 2.96, 12.63, 3.48, fill_color=WHITE, border_color=BORDER_PURPLE, border_pt=1.2)
    add_picture_fit(s10, FIG_DSE_MIX, 0.48, 3.02, 12.37, 3.36)

    add_bottom_banner(s10, "核心负载分化：Full Attention 在 P2–P4 仍将 87.2% 算力钉死在 FP8；Sparse+SWA 使 FP4 占比在 P3–P4 提前飙升至 65.5%–91.9%。")
    set_notes(
        s10,
        "【第 10 页｜约 35 秒】\n"
        "在负载侧，我们基于 2,047 条真实 Agent 长上下文 Prefill 请求，选取传统全注意力的 Qwen3-32B 与稀疏注意力的 DeepSeek-V4.1 Flash 两类代表架构。\n\n"
        "如右上表所示，按算子对量化的敏感度由低到高，我们构造了 P0 到 P5 六档单调低精度迁移路径：从原生精度 P0，依次将 FFN、注意力投影和 Attention Core 推进至 FP8（P1–P2），再逐步下探至混合 FP4（P3–P4）直至全 FP4（P5）。\n\n"
        "下方柱状图直观揭示了两种架构的根本分化：在全注意力的 Qwen3 上，即便把全部 FFN 和投影层都量化到 FP4，Attention Core 仍把 87.2% 的计算量钉死在 FP8；"
        "而在稀疏注意力的 DeepSeek 上，Attention 占比被压到 8.1%，FP4 计算量在 P3、P4 就提前飙升至 65.5% 到 91.9%。"
    )

    # =========================================================================
    # SLIDE 11: 多场景加速比评估与算力配比选型建议 (45s)
    # =========================================================================
    s11 = prs.slides.add_slide(layout_title_only)
    set_slide_title(s11, "联合性能评估：双模型多场景加速比与算力配比选型依据")
    add_section_pill(s11, "三、软硬件联合建模")

    add_card(s11, 0.35, 0.94, 6.22, 3.68, fill_color=WHITE, border_color=ACCENT_ORANGE, border_pt=1.1)
    add_tag_bar(s11, 0.48, 1.02, 5.96, 0.30, "Qwen3-32B（Full Attention）：P2–P4 靠 FP8，P5 才释放 FP4", fill_color=ACCENT_ORANGE, font_size=10.4)
    add_picture_fit(s11, FIG_QWEN3_CURVE, 0.44, 1.36, 6.04, 3.20)

    add_card(s11, 6.76, 0.94, 6.22, 3.68, fill_color=WHITE, border_color=ACCENT_GREEN, border_pt=1.1)
    add_tag_bar(s11, 6.89, 1.02, 5.96, 0.30, "DeepSeek-V4.1-Flash（Sparse+SWA）：P3–P4 提前释放 FP4 红利", fill_color=ACCENT_GREEN, font_size=10.4)
    add_picture_fit(s11, FIG_DS_CURVE, 6.85, 1.36, 6.04, 3.20)

    rec_cards = [
        ("1. 通用稳健选型（最小最大差距）→ 1:4:8", PURPLE, LIGHT_PURPLE,
         "• 跨阶段单点最优彼此冲突；1:4:8 在两模型均以最低最大差距 (25.6%) 夺冠，DeepSeek 全程正加速 (1.11×–1.61×)；\n• 若面向 Full-Attn 且不押注 P5，近期可选 1:4:4 (1.33×)。"),
        ("2. 90% 保底一技之长 → 1:2:6 / 1:2:8", ACCENT_GREEN, LIGHT_GREEN,
         "• 在传统高精度阶段守住 ≥92%–94% 性能底线；\n• Full-Attn 生态保守试水选 1:2:6 (峰值 1.42×)；Sparse 生态可放心上探零暗硅甜点 1:2:8 (峰值 1.78×)。"),
        ("3. 80% 保底极致 FP4 → 1:2:12", ACCENT_BLUE, LIGHT_BLUE,
         "• 允许非优势阶段回退至 0.81×–0.84×；\n• 两类模型 P5 峰值均达 2.17×，代表下一代纯 FP4 推理芯片的硬件实用上限（帕累托前沿见备用页 B3）。"),
    ]
    rx = 0.35
    rw = 4.09
    rgap = 0.18
    for rtitle, rcol, rbg, rbody in rec_cards:
        add_card(s11, rx, 4.74, rw, 1.72, fill_color=rbg, border_color=rcol, radius=0.06, border_pt=1.2)
        add_tag_bar(s11, rx + 0.10, 4.82, rw - 0.20, 0.30, rtitle, fill_color=rcol, text_color=WHITE, font_size=10.2)
        add_textbox(s11, rx + 0.12, 5.18, rw - 0.24, 1.22, [rbody], default_size=9.6, line_spacing=1.18)
        rx += rw + rgap

    add_bottom_banner(s11, "单点最优在演进周期内互相冲突；联合分析明确指向三类路线：通用稳健 1:4:8、90% 保底 1:2:6/1:2:8、极致 FP4 1:2:12。")
    set_notes(
        s11,
        "【第 11 页｜约 45 秒】\n"
        "将前页计算量与 6 种可行配比的有效算力耦合，得到两类模型在 P0 到 P5 下的加速比曲线。\n\n"
        "可以看到，单一阶段的最优解在整个芯片生命周期里是互相冲突的：在 Qwen3 的 P2 到 P4，纯扩 FP4 反而因核数减少变慢，必须靠 1:4:4 或 1:4:8 拿到约 1.30 倍收益；"
        "但一旦进入 P5，1:4:4 会暴跌至 0.86 倍。而在 DeepSeek 上，稀疏注意力使 FP4 收益从 P3、P4 就提前爆发。\n\n"
        "因此，面向不同产品定位我们给出三类清晰选型依据：\n"
        "第一，通用稳健型首选 1:4:8，在两类模型上均以最小最大差距 25.6% 夺冠，在 DeepSeek 上更是全阶段正加速（若 Full Attention 明确不押注全 FP4，近期可选 1:4:4）；\n"
        "第二，押注 FP4 且要求传统场景保底 90%，Full Attention 生态选 1:2:6（1.42 倍），Sparse 生态可上零暗硅甜点 1:2:8（1.78 倍）；\n"
        "第三，允许 80% 保底、追求极致 FP4 推理，两模型共同指向 1:2:12（2.17 倍）这一实用上限。"
    )

    # =========================================================================
    # SLIDE 12: 四、后续工作规划 (25s)
    # =========================================================================
    s12 = prs.slides.add_slide(layout_title_only)
    set_slide_title(s12, "后续工作规划：DP 低功耗深化、Prefill 建模完善与论文撰写")
    add_section_pill(s12, "四、后续规划与成果")

    tasks = [
        ("1. 电路侧：DP 层级低功耗深化优化", ACCENT_ORANGE, LIGHT_ORANGE,
         "针对 FP8 扩展触发功耗墙的痛点，探索精细化操作数隔离与局部时钟门控优化，进一步压低高配比单 DP 功耗。"),
        ("2. 建模侧：Prefill 联合建模精细化与稳健性验证", PURPLE, LIGHT_PURPLE,
         "补充宽 K 维度在小矩阵下的映射利用率折损模型、同配比 K-扩展 vs. N-扩展系统对照，以及 (α, γ) 经验参数敏感性验证。"),
        ("3. 负载侧：拓展模型架构与真实业务场景", ACCENT_BLUE, LIGHT_BLUE,
         "在现有 Full / Sparse Attention 基础上纳入混合线性注意力（如 Qwen4 DeltaNet）及多类真实 Prefill 上下文 Trace。"),
        ("4. 论文侧：学位论文撰稿、图表精修与答辩准备", ACCENT_GREEN, LIGHT_GREEN,
         "系统整合四章主体内容与全链路实测数据，推进校企导师多轮审阅修改、盲审送审及最终毕业答辩。"),
    ]
    yt = 0.98
    for title, col, bg, body in tasks:
        add_card(s12, 0.35, yt, 7.65, 1.24, fill_color=bg, border_color=col, radius=0.06, border_pt=1.1)
        add_textbox(s12, 0.50, yt + 0.08, 7.35, 0.30, [(title, "", col, 12.2)])
        add_textbox(s12, 0.50, yt + 0.42, 7.35, 0.74, [body], default_size=10.8, line_spacing=1.20)
        yt += 1.38

    add_card(s12, 8.20, 0.98, 4.78, 5.42, fill_color=WHITE, border_color=BORDER_PURPLE, border_pt=1.2)
    add_tag_bar(s12, 8.35, 1.10, 4.48, 0.36, "后续里程碑与交付计划", fill_color=DARK_PURPLE, font_size=11.6)
    ts = s12.shapes.add_table(5, 2, Inches(8.35), Inches(1.62), Inches(4.48), Inches(4.54)).table
    style_table(
        ts, [1.26, 3.22],
        ["阶段", "核心交付物"],
        [
            ["阶段 A\n电路优化", "DP 层 FP8 低功耗优化与 N12 复测验证"],
            ["阶段 B\n建模完善", "宽 K 利用率折损 + K/N 扩展对照 + (α, γ) 敏感性验证"],
            ["阶段 C\n论文初稿", "完成学位论文全稿撰写与全链路图表规范化"],
            ["阶段 D\n盲审答辩", "校企导师审阅定稿、盲审送审与毕业答辩"],
        ],
        font_size=10.6, highlight_rows={0, 1},
    )
    ts.rows[0].height = Inches(0.46)
    for ri in range(1, 5):
        ts.rows[ri].height = Inches(1.02)

    add_bottom_banner(s12, "课题主体研究已完成约 85%，后续紧扣 DP 低功耗与 Prefill 算力配比建模深化，稳步推进论文高质量定稿。")
    set_notes(
        s12,
        "【第 12 页｜约 25 秒】\n"
        "下一步工作围绕四个方向推进：第一，在电路侧探索 DP 层级针对 FP8 扩展的精细化低功耗优化；"
        "第二，在建模侧聚焦 Prefill 场景，补齐宽 K 维度映射利用率折损、K 扩展与 N 扩展系统对照以及经验参数敏感性验证；"
        "第三，扩展线性注意力等更多模型架构与业务 Trace；最后高质量完成毕业论文的撰写与定稿。"
    )

    # =========================================================================
    # SLIDE 13: 阶段性成果与主要参考文献 (10s)
    # =========================================================================
    s13 = prs.slides.add_slide(layout_title_only)
    set_slide_title(s13, "阶段性研究成果与主要参考文献")
    add_section_pill(s13, "四、后续规划与成果")

    add_card(s13, 0.35, 0.94, 12.63, 2.74, fill_color=LIGHT_PURPLE, border_color=BORDER_PURPLE, radius=0.06, border_pt=1.1)
    add_tag_bar(s13, 0.50, 1.04, 2.40, 0.32, "研究成果（专利与论文）", fill_color=PURPLE, font_size=11.2)
    add_textbox(s13, 0.52, 1.40, 12.30, 2.22, [
        ("发明专利：", "", DARK_PURPLE, 10.6),
        ("[1] ", "宋晓有, 刘威, 马鸣远, 何虎. 一种张量计算协处理器. 申请号: 202511404187.6（进入实质审查）.", TEXT_DARK, 10.0),
        ("发表论文：", "", DARK_PURPLE, 10.6),
        ("[1] ", "X. Song, W. Liu, W. He, X. Yuan, et al., \"DP-Puzzle: Exploring Throughput Ratios in Multi-Precision Tensor Cores with Composable Dot-Product Units,\" Design Automation Conference (DAC), 2027 (Under Review).", TEXT_DARK, 9.8),
        ("[2] ", "W. Liu, Y. Yu, Q. Liu, X. Song, et al., \"TensorGauge: A Pre-Silicon End-to-End Framework for Quantifying Numerical Effects of Tensor Core Microarchitecture in GEMM,\" Proc. 33rd IEEE ARITH, 2026, pp. 145–152.", TEXT_DARK, 9.8),
        ("[3] ", "W. Liu, M. Ma, Y. Yu, X. Song, et al., \"TensorForge: Synthesis-Backed Design Space Exploration of Multi-Precision Tensor Core Microarchitectures,\" Proc. IEEE/ACM ICCAD, 2026.", TEXT_DARK, 9.8),
    ], default_size=9.8, default_color=TEXT_DARK, line_spacing=1.14)

    add_card(s13, 0.35, 3.80, 12.63, 3.24, fill_color=BG_LIGHT, border_color=BORDER_GRAY, radius=0.06)
    add_tag_bar(s13, 0.50, 3.90, 2.40, 0.32, "主要参考文献", fill_color=DARK_PURPLE, font_size=11.2)
    add_textbox(s13, 0.52, 4.26, 12.30, 2.72, [
        ("[1] ", "Qwen Team, \"Qwen3 Technical Report,\" arXiv:2505.09388, 2025; Y. Chen et al., \"RaZeR: Pushing the Limits of NVFP4 Quantization with Redundant Zero Remapping,\" arXiv:2501.04052, 2025."),
        ("[2] ", "OCP Microscaling Formats (MX) Specification v1.0, 2023; B. D. Rouhani et al., \"With Shared Microexponents, A Little Shifting Goes a Long Way,\" ISCA 2023."),
        ("[3] ", "P. Xie et al., \"Bit-Accurate Modeling of GPU Matrix Multiply-Accumulate Units (MMA-Sim),\" arXiv:2511.10909, 2025."),
        ("[4] ", "NVIDIA Blackwell / B300 / Rubin, AMD CDNA4 (MI355X/MI455X), AWS Trainium2/Trainium3 & Huawei Ascend 950PR/960PR Architecture Specifications."),
        ("[5] ", "Huawei HiFloat4 (HiF4) Hierarchical Microscaling Format Technical Report."),
        ("[6] ", "N. Rout and B. Tine, \"Ten-Four: An Open-Source Fused Dot Product Unit for Mixed-Precision GPGPU Tensor Cores,\" arXiv:2512.00053v3, 2026."),
        ("[7] ", "J. Wang et al., \"TransDot: An Area-efficient Reconfigurable Floating-Point Unit for Trans-Precision Dot-Product Accumulation,\" Proc. IEEE FCCM, pp. 171–175, 2026."),
        ("[8] ", "L. Bertaccini et al., \"MiniFloats on RISC-V Cores: ISA Extensions With Mixed-Precision Short Dot Products,\" IEEE Trans. Emerg. Topics Comput., vol. 12, no. 4, pp. 1040–1055, 2024."),
    ], default_size=9.4, default_color=TEXT_DARK, line_spacing=1.12)
    set_notes(
        s13,
        "【第 13 页｜约 10 秒】\n"
        "这是我目前已取得的阶段性发明专利、论文成果以及主要参考文献。"
    )

    # =========================================================================
    # SLIDE 14: 致谢封底 (5s)
    # =========================================================================
    s14 = prs.slides.add_slide(layout_cover)
    for sh in s14.placeholders:
        if sh.placeholder_format.idx == 0:
            sh.text = "敬请各位老师批评指正！"
        elif sh.placeholder_format.idx == 1:
            sh.text = "宋晓有\n清华大学集成电路学院   华为技术有限公司\n2026年12月"
    set_notes(
        s14,
        "【第 14 页｜约 5 秒】\n"
        "我的中期汇报到此结束，感谢各位老师的聆听，恳请各位老师批评指正！\n"
        "（注：第 15–18 页为隐藏备用页 B1–B4，Q&A 时按对应页码跳转即可。）"
    )

    # =========================================================================
    # BACKUP B1 (Slide 15, HIDDEN): 大模型多格式量化实证与存储压缩收益
    # =========================================================================
    sb1 = prs.slides.add_slide(layout_title_only)
    hide_slide(sb1)
    set_slide_title(sb1, "【备用 B1】大模型多格式权重-激活量化收益与精度边界分析")
    add_section_pill(sb1, "备用页 B1（隐藏）", fill_color=TEXT_GRAY)

    add_tag_bar(sb1, 0.35, 0.94, 7.25, 0.34, "表 1  Qwen3 系列模型权重与激活双量化效果 [1]", fill_color=DARK_PURPLE, font_size=11.5)
    tq = sb1.shapes.add_table(12, 7, Inches(0.35), Inches(1.32), Inches(7.25), Inches(3.26)).table
    q_widths = [1.85, 0.85, 0.95, 0.85, 0.95, 0.85, 0.95]
    for ci, w in enumerate(q_widths):
        tq.columns[ci].width = Inches(w)
    tq.cell(0, 0).merge(tq.cell(1, 0))
    tq.cell(0, 1).merge(tq.cell(0, 2))
    tq.cell(0, 3).merge(tq.cell(0, 4))
    tq.cell(0, 5).merge(tq.cell(0, 6))
    format_cell_text(tq.cell(0, 0), "量化格式", font_size=10.0, bold=True, color=WHITE, bg=PURPLE)
    format_cell_text(tq.cell(0, 1), "Qwen3-4B", font_size=10.0, bold=True, color=WHITE, bg=PURPLE)
    format_cell_text(tq.cell(0, 3), "Qwen3-8B", font_size=10.0, bold=True, color=WHITE, bg=PURPLE)
    format_cell_text(tq.cell(0, 5), "Qwen3-14B", font_size=10.0, bold=True, color=WHITE, bg=PURPLE)
    for ci in range(7):
        set_cell_border(tq.cell(0, ci), top=(1.2, "551A64"), bottom=(0.5, "D3B3DA"))
    for ci, shdr in enumerate(["", "PPL", "准确率(%)", "PPL", "准确率(%)", "PPL", "准确率(%)"]):
        if ci > 0:
            format_cell_text(tq.cell(1, ci), shdr, font_size=9.5, bold=True, color=WHITE, bg=DARK_PURPLE)
            set_cell_border(tq.cell(1, ci), top=(0.5, "D3B3DA"), bottom=(1.0, "551A64"))
    set_cell_border(tq.cell(0, 0), top=(1.2, "551A64"), bottom=(1.0, "551A64"))

    q_rows = [
        ("BF16 (基准)",       "13.66", "69.95", "9.72",  "73.67", "8.65", "78.60", None),
        ("MXFP8 E5M2",        "13.98", "68.53", "9.83",  "73.33", "8.71", "77.26", None),
        ("MXFP8 E4M3",        "13.84", "69.84", "9.77",  "73.58", "8.67", "78.26", None),
        ("MXFP6 E3M2",        "14.00", "68.49", "9.84",  "73.28", "8.71", "77.12", None),
        ("MXFP6 E2M3",        "13.84", "69.49", "9.75",  "73.75", "8.66", "78.11", LIGHT_GREEN),
        ("MXINT8",            "13.67", "69.68", "9.73",  "74.05", "8.65", "78.56", None),
        ("INT8 (Per-Tok/Ch)", "13.72", "68.72", "9.64",  "73.51", "8.71", "77.21", LIGHT_BLUE),
        ("MXFP4",             "17.01", "62.14", "10.94", "67.30", "9.89", "73.25", LIGHT_ORANGE),
        ("NVFP4",             "13.94", "65.00", "10.01", "72.75", "8.92", "76.61", LIGHT_PURPLE),
        ("HiF4",              "15.17", "66.51", "10.18", "71.95", "9.02", "76.18", LIGHT_PURPLE),
    ]
    for ri, row in enumerate(q_rows, 2):
        vals, custom_bg = row[:7], row[7]
        bg = custom_bg if custom_bg is not None else (WHITE if ri % 2 == 0 else BG_LIGHT)
        b_bot = (1.2, "551A64") if ri == len(q_rows) + 1 else (0.4, "DCE0E6")
        for ci, v in enumerate(vals):
            is_bad = (vals[0] == "MXFP4" and ci in (2, 4, 6))
            is_key = (vals[0] in ("NVFP4", "HiF4", "MXFP6 E2M3", "INT8 (Per-Tok/Ch)") and ci == 0)
            col = ACCENT_ORANGE if is_bad else (PURPLE if is_key else TEXT_DARK)
            format_cell_text(tq.cell(ri, ci), v, font_size=9.5, bold=(ci == 0 or is_bad), color=col,
                             align=PP_ALIGN.LEFT if ci == 0 else PP_ALIGN.CENTER, bg=bg)
            set_cell_border(tq.cell(ri, ci), top=None, bottom=b_bot)

    tbl_shape = sb1.shapes.add_table(5, 5, Inches(0.35), Inches(4.70), Inches(7.25), Inches(1.70))
    style_table(
        tbl_shape.table, [1.85, 1.15, 1.35, 1.45, 1.45],
        ["数值格式档位", "块大小", "含Scale有效位宽", "显存压缩比", "14B权重占用"],
        [
            ["BF16 (高精度基准)", "-", "16.00 bit", "1.00×", "~28.0 GB"],
            ["MXFP8 / INT8", "32 / Ch", "8.25 / 8.00 bit", "1.94× / 2.0×", "~14.4 GB"],
            ["MXFP6 (E2M3/E3M2)", "32", "6.25 bit", "2.56×", "~10.9 GB"],
            ["NVFP4 / HiF4 (vs MXFP4)", "16 / 64 (32)", "4.50 bit (4.25b)", "3.56× (3.76×)", "~7.9 GB (单卡可放)"],
        ],
        font_size=10.4, highlight_rows={3},
    )

    add_card(sb1, 7.80, 0.95, 5.18, 5.45, fill_color=WHITE, border_color=BORDER_PURPLE, border_pt=1.1)
    add_tag_bar(sb1, 7.95, 1.06, 4.88, 0.34, "异构微缩放格式布局 [2][5] 与量化结论", fill_color=PURPLE, font_size=11.4)
    add_picture_fit(sb1, os.path.join(MEDIA_DIR, "image9.png"), 7.92, 1.48, 4.94, 2.38)
    add_textbox(sb1, 7.95, 3.94, 4.88, 2.36, [
        ("1. 4-bit 需多级细粒度缩放：", "裸 MXFP4 掉点 5.3%–7.8%，NVFP4/HiF4 仅增 0.25 bit 即挽回至距 BF16 0.9%–2.0%。", ACCENT_ORANGE),
        ("2. 8/6-bit 优选 E4M3 / E2M3：", "MXFP6 E2M3 精度逼近 E4M3 且再省 24% 显存。", ACCENT_GREEN),
        ("3. 规模越大越友好：", "线性层 FP4 掉点收窄但敏感层仍需高精度，驱动多精度非对称配比。", PURPLE),
    ], default_size=10.2, line_spacing=1.18)
    add_bottom_banner(sb1, "为硬件原生支持 11 种精度格式（含 NVFP4/HiF4、MXFP6 E2M3 与多级缩放）提供直接算法证据。")
    set_notes(sb1, "【备用页 B1｜Q&A 专用】若评委追问“为什么要支持 11 种精度（含 NVFP4/HiF4/MXFP6 E2M3）”，切到此页。")

    # =========================================================================
    # BACKUP B2 (Slide 16, HIDDEN): 精度位宽扫描、K=16 并行度折中与同类 DP PPA 对比
    # =========================================================================
    sb2 = prs.slides.add_slide(layout_title_only)
    hide_slide(sb2)
    set_slide_title(sb2, "【备用 B2】精度位宽扫描、基础并行度折中与同类点积单元 PPA 对比")
    add_section_pill(sb2, "备用页 B2（隐藏）", fill_color=TEXT_GRAY)

    add_card(sb2, 0.35, 0.94, 5.85, 5.50, fill_color=WHITE, border_color=ACCENT_GREEN, border_pt=1.2)
    add_tag_bar(sb2, 0.46, 1.04, 5.63, 0.32, "1. 两级移位位宽精度扫描（对标 NVIDIA B200 精度水平）", fill_color=ACCENT_GREEN, font_size=10.8)
    add_picture_fit(sb2, FIG_WIDTH_SWEEP, 0.46, 1.40, 5.63, 1.85)
    add_textbox(sb2, 0.46, 3.30, 5.63, 3.05, [
        ("• Golden 与测试集：", "256-bit MPFR→FP32 为无损真值、实测 B200 为标尺，覆盖 11 格式 308,500 笔点积（含 Qwen3-8B 真实切片与极端压测）。"),
        ("• S3 = 27 bit (F=25)：", "65/65 非 FP4 浮点桶全过，Qwen3-8B Hit@1ULP 达 99.88%–100%，优于 B200 (99.07%–99.85%)。", ACCENT_GREEN),
        ("• S6 = 36 bit (MXFP4 F=26, NVFP4/HiF4 F=24)：", "MXFP4/NVFP4 达成不低于 B200 的 0.0% 零劣化；INT8 逐位精确。", PURPLE),
    ], default_size=9.5, line_spacing=1.18)

    add_card(sb2, 6.36, 0.94, 6.62, 2.45, fill_color=WHITE, border_color=BORDER_PURPLE, border_pt=1.1)
    add_tag_bar(sb2, 6.48, 1.03, 6.38, 0.30, "2. 资源复用的基础并行度折中（选型 K_BF16 = 16）", fill_color=PURPLE, font_size=10.8)
    add_picture_fit(sb2, FIG_DIMK_EFF, 6.46, 1.38, 3.04, 1.94)
    add_textbox(sb2, 9.54, 1.37, 3.36, 1.98, [
        ("• 后端摊薄（K=4→16）：", "单位并行度面积降 9.56%，面效升至 2.312 TFLOPS/mm²。", PURPLE),
        ("• 饱和与违例（K=32/64）：", "K=32 面效持平 (2.303)；K=64 在 1 GHz setup 违例 (−63.9 ps)。", ACCENT_ORANGE),
        ("• 定型基线：", "锁定 K_BF16=16（T8H16Q32E64）。"),
    ], default_size=9.2, line_spacing=1.16)

    add_card(sb2, 6.36, 3.49, 6.62, 2.95, fill_color=WHITE, border_color=ACCENT_BLUE, border_pt=1.1)
    add_tag_bar(sb2, 6.48, 3.58, 6.38, 0.30, "3. 同类多精度点积单元 PPA 横向对比（含工艺归一化）", fill_color=ACCENT_BLUE, font_size=10.5)
    t_cmp = sb2.shapes.add_table(6, 5, Inches(6.46), Inches(3.93), Inches(6.42), Inches(2.14)).table
    style_table(
        t_cmp, [1.14, 1.56, 1.24, 1.16, 1.32],
        ["指标", "Ten-Four v3 [6]\n(原始 | 14nm‡)", "TransDot [7]", "MiniFloats [8]", "本文\n(DP-Puzzle)"],
        [
            ["工艺 / 电压", "7nm(0.7V) | 14nm‡", "12nm / 0.8V", "12nm / 0.8V", "12nm / 0.7V"],
            ["频率 (GHz)", "1.58 | 1.40", "1.00", "1.26", "1.20"],
            ["面积 (µm²)", "4,650 | 33,800", "≈6,000", "19,000", "14,277"],
            ["能效\n(TFLOPS/W)", "Peak 2.77* | 1.60*", "FP16:0.56  FP8:1.19\nFP4:2.44", "FP16:0.82†\nFP8:1.63", "BF16:2.45  MXFP8:4.49\nMXFP4:11.99"],
            ["面效\n(TFLOPS/mm²)", "BF16/FP16: 5.42 | 0.66\nFP8/BF8: 10.84 | 1.32", "FP16:0.67  FP8:1.33\nFP4:2.67", "FP16:0.53\nFP8:1.06", "BF16:2.69  MXFP8:5.38\nMXFP4:10.76"],
        ],
        header_bg=DARK_PURPLE, font_size=8.0, highlight_rows={3, 4},
    )
    add_textbox(sb2, 6.46, 6.10, 6.42, 0.30, [
        ("注：‡ 经 DeepScaleTool 将 Ten-Four 由 7nm 缩放至 14nm 以便跨工艺对比；* 原文仅报峰值能效；† 引自 MPICC。", "", TEXT_MUTED, 7.6)
    ])
    add_bottom_banner(sb2, "锁定 S3=27b / S6=36b 达不低于 B200 精度并定型 K=16；12 nm 近似同工艺下本文能效与面效显著领先同类工作。")
    set_notes(sb2, "【备用页 B2｜Q&A 专用】若评委追问“对齐位宽怎么确定的、为什么选 K=16、比 TransDot/Ten-Four 好在哪”，切到此页。")

    # =========================================================================
    # BACKUP B3 (Slide 17, HIDDEN): 双模型帕累托保底-峰值前沿
    # =========================================================================
    sb3 = prs.slides.add_slide(layout_title_only)
    hide_slide(sb3)
    set_slide_title(sb3, "【备用 B3】双模型保底-峰值帕累托前沿（90% / 80% 保底专精依据）")
    add_section_pill(sb3, "备用页 B3（隐藏）", fill_color=TEXT_GRAY)

    add_card(sb3, 0.35, 0.95, 6.22, 5.45, fill_color=WHITE, border_color=ACCENT_ORANGE, border_pt=1.1)
    add_tag_bar(sb3, 0.48, 1.06, 5.96, 0.32, "Qwen3-32B（Full Attention）：保底-峰值帕累托前沿", fill_color=ACCENT_ORANGE, font_size=10.8)
    add_picture_fit(sb3, FIG_QWEN3_PARETO, 0.46, 1.48, 6.00, 4.78)

    add_card(sb3, 6.76, 0.95, 6.22, 5.45, fill_color=WHITE, border_color=ACCENT_GREEN, border_pt=1.1)
    add_tag_bar(sb3, 6.89, 1.06, 5.96, 0.32, "DeepSeek-V4.1-Flash（Sparse+SWA）：保底-峰值帕累托前沿", fill_color=ACCENT_GREEN, font_size=10.8)
    add_picture_fit(sb3, FIG_DS_PARETO, 6.87, 1.48, 6.00, 4.78)

    add_bottom_banner(sb3, "绿区（≥90% 保底）：Full-Attn 选 1:2:6 (1.42×)，Sparse 选 1:2:8 (1.78×)；橙区（≥80% 保底）：两模型均指向 1:2:12 (2.17×)；星标 1:4:8 均衡最优。")
    set_notes(sb3, "【备用页 B3｜Q&A 专用】若评委追问“90%/80% 保底和最小最大后悔值是怎么选出来的”，切到此页展示两张大图。")

    # =========================================================================
    # BACKUP B4 (Slide 18, HIDDEN): (α, γ) 经验参数敏感性稳健验证
    # =========================================================================
    sb4 = prs.slides.add_slide(layout_title_only)
    hide_slide(sb4)
    set_slide_title(sb4, "【备用 B4】微架构经验参数 (α, γ) 扰动稳健性验证相图")
    add_section_pill(sb4, "备用页 B4（隐藏）", fill_color=TEXT_GRAY)

    add_card(sb4, 0.35, 0.95, 12.63, 5.45, fill_color=WHITE, border_color=BORDER_PURPLE, border_pt=1.2)
    add_tag_bar(sb4, 0.50, 1.06, 8.80, 0.34, "在 α∈[0.25, 0.45] × γ∈[0.50, 0.80] 宽幅摄动下，均衡选型胜率高达 94.3%–100.0%", fill_color=DARK_PURPLE, font_size=11.0)
    add_picture_fit(sb4, FIG_DSE_SENS, 0.48, 1.48, 12.37, 4.82)

    add_bottom_banner(sb4, "核心选型结论不依赖特定经验参数点（α=32.7%, γ=65%），在宽幅微架构占比摄动下具备极高工程稳健性。")
    set_notes(sb4, "【备用页 B4｜Q&A 专用】若评委质疑“面积占 32.7%、功耗占 65% 不准怎么办”，切到此页证明全区间胜率 94.3%–100%。")

    prs.save(OUT_PATH)
    print(f"SUCCESS: Saved {len(prs.slides)} slides (14 visible + 4 hidden backup) to {OUT_PATH}")


if __name__ == "__main__":
    build_deck()
