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
UPLOAD_DIR = ASSETS_DIR
MEDIA_DIR = ASSETS_DIR
OUT_DIR = BASE_DIR
os.makedirs(OUT_DIR, exist_ok=True)
OUT_PATH = os.path.join(OUT_DIR, "面向LLM量化的多精度硬件架构设计与算力配比研究_中期答辩.pptx")

# Latest project figures & architecture diagrams
FIG_DP_ARCH = os.path.join(ASSETS_DIR, "DP_architecture_1:2:4.png")
FIG_E64_GRP = os.path.join(ASSETS_DIR, "E64_GROUP.png")
FIG_Q32E64_GRP = os.path.join(ASSETS_DIR, "Q32E64_GROUP.png")
FIG_Q32_GRP = os.path.join(ASSETS_DIR, "Q32_GROUP.png")
FIG_WIDTH_SWEEP = os.path.join(REPO_DIR, "lab", "shift_width", "figures", "out", "s3_s6_width_sweep.png")
FIG_DIMK_EFF = os.path.join(REPO_DIR, "figure", "dp_dimk_select", "out", "dp_top_dimk_area_efficiency_20261204.png")
FIG_11_RATIOS = os.path.join(REPO_DIR, "figure", "DP_area_power", "out", "dp_area_power_11_ratios_20261204.png")
DSE_OUT_DIR = os.path.join(REPO_DIR, "ratio_dse", "dse", "results-multi-model")
FIG_DSE_BUDGET = os.path.join(DSE_OUT_DIR, "fig1_hardware_budget.png")
FIG_DSE_PARETO = os.path.join(DSE_OUT_DIR, "fig2_pareto_strategy.png")
FIG_DSE_PHASE = os.path.join(DSE_OUT_DIR, "fig3_alpha_beta_minimax.png")
FIG_DSE_HEATMAP = os.path.join(DSE_OUT_DIR, "fig4_scenario_heatmap.png")

# Tsinghua Palette
PURPLE = RGBColor(0x82, 0x31, 0x8E)      # Official Tsinghua Purple from template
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


def set_slide_title(slide, title_text, font_size=22):
    for sh in slide.placeholders:
        if sh.placeholder_format.idx == 0:
            sh.left = Inches(0.30)
            sh.top = Inches(0.09)
            sh.width = Inches(10.0)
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


def add_tag_bar(slide, left, top, width, height, text, fill_color=PURPLE, text_color=WHITE, font_size=13):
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


def add_textbox(slide, left, top, width, height, lines, default_size=13, default_color=TEXT_DARK, line_spacing=1.18, align=PP_ALIGN.LEFT):
    """
    lines: list of tuples (bold_prefix, normal_text, opt_color_override, opt_size_override)
           or plain strings
    """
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
    add_textbox(slide, 0.50, 6.62, 12.35, 0.38, [(prefix, text, PURPLE, 13)], default_size=13, default_color=TEXT_DARK, line_spacing=1.05)


def add_section_pill(slide, section_label):
    # Subtle top-right pill indicating current section
    add_tag_bar(slide, 10.75, 0.18, 2.25, 0.38, section_label, fill_color=DARK_PURPLE, text_color=WHITE, font_size=11)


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
    cell.margin_left = Inches(0.05)
    cell.margin_right = Inches(0.05)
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


def style_table(table, col_widths, headers, rows, header_bg=PURPLE, font_size=11.5, highlight_rows=None):
    highlight_rows = highlight_rows or set()
    for i, w in enumerate(col_widths):
        table.columns[i].width = Inches(w)
    # Header
    for c_idx, h_text in enumerate(headers):
        cell = table.cell(0, c_idx)
        format_cell_text(cell, h_text, font_size=font_size, bold=True, color=WHITE, align=PP_ALIGN.CENTER, bg=header_bg)
        set_cell_border(cell, top=(1.2, "551A64"), bottom=(1.0, "551A64"), left=None, right=None)
    # Rows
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
                bg=bg
            )
            set_cell_border(cell, top=None, bottom=b_bot, left=None, right=None)


def build_deck():
    prs = Presentation(TEMPLATE_PATH)

    # 1. Fix Slide 1 (Cover) typo & ensure crisp formatting
    s1 = prs.slides[0]
    for sh in s1.shapes:
        if sh.has_text_frame:
            for p in sh.text_frame.paragraphs:
                for r in p.runs:
                    if "集成电路学学院" in r.text:
                        r.text = r.text.replace("集成电路学学院", "集成电路学院")

    # 2. Update Slide 2 (TOC) to match the clean 4-part structure
    s2 = prs.slides[1]
    for sh in s2.shapes:
        if sh.has_text_frame and "研究背景" in sh.text_frame.text:
            tf = sh.text_frame
            tf.clear()
            toc_items = [
                ("一、研究背景与意义", ["大语言模型与 AI 芯片迭代差异及算力配比分化"]),
                ("二、研究内容与进展", [
                    "多精度格式模型量化精度与压缩成本",
                    "多精度资源复用点积单元微架构与精度/PPA 评估",
                    "11 种非对称算力配比点积单元设计与 PPA 分析",
                    "面积-功耗双约束下的多模型软硬件联合 DSE 选型",
                ]),
                ("三、下一步工作计划", ["片上存储/访存带宽耦合深化与毕业论文撰写"]),
                ("四、附录", ["阶段性研究成果与主要参考文献"]),
            ]
            for idx, (sec, subs) in enumerate(toc_items):
                p1 = tf.paragraphs[0] if idx == 0 else tf.add_paragraph()
                p1.level = 0
                p1.space_before = Pt(12 if idx > 0 else 2)
                p1.space_after = Pt(3)
                r1 = p1.add_run()
                r1.text = sec
                r1.font.name = FONT_CN
                r1.font.size = Pt(26)
                r1.font.bold = True
                r1.font.color.rgb = PURPLE

                for sub in subs:
                    p2 = tf.add_paragraph()
                    p2.level = 2
                    p2.space_after = Pt(3)
                    r2 = p2.add_run()
                    r2.text = sub
                    r2.font.name = FONT_CN
                    r2.font.size = Pt(15)
                    r2.font.bold = False
                    r2.font.color.rgb = TEXT_GRAY

    # Remove old slides 3..7 (indices 2..6); we will recreate clean slides and closing slide
    for _ in range(5):
        remove_slide(prs, 2)

    layout_title_only = prs.slide_layouts[6]  # '仅标题'
    layout_cover = prs.slide_layouts[0]       # '标题幻灯片'

    # =========================================================================
    # SLIDE 3: 一、研究背景与意义 (1/2) — 模型与硬件迭代差异及AI芯片算力配比分化
    # =========================================================================
    s3 = prs.slides.add_slide(layout_title_only)
    set_slide_title(s3, "研究背景：模型与芯片迭代差异及AI芯片算力配比分化")
    add_section_pill(s3, "一、研究背景与意义")

    # Left column: Model evolution & multi-precision demand
    add_card(s3, 0.35, 0.95, 6.10, 5.45, fill_color=WHITE, border_color=BORDER_GRAY)
    add_tag_bar(s3, 0.50, 1.08, 3.40, 0.36, "大模型演进与多精度计算需求", fill_color=PURPLE, font_size=12.2)
    add_picture_fit(s3, os.path.join(MEDIA_DIR, "image3.png"), 0.48, 1.52, 5.84, 2.75)
    add_textbox(s3, 0.52, 4.32, 5.76, 1.98, [
        ("• 参数与算力激增：", "大模型以 3~5 个月速度迭代，参数迈向万亿级，数据存储访存与计算成为核心瓶颈。"),
        ("• 多精度计算共存：", "Attention 等敏感层当前仍依赖 BF16 高精度；QKV 投影、FFN/MoE 等主体线性层已向 FP8/FP4 演进。"),
        ("• 低精度量化趋势：", "权重+激活(W+A)低精度量化成为同时缓解显存墙与释放硬件算力的主流路径。"),
    ], default_size=12.0, line_spacing=1.20)

    # Right column: Native PowerPoint Vendor Ratio Table (incl. AWS Trainium2/3) + Core Motivation
    add_card(s3, 6.65, 0.95, 6.33, 5.45, fill_color=WHITE, border_color=BORDER_GRAY)
    add_tag_bar(s3, 6.80, 1.08, 4.85, 0.36, "AI芯片张量算力配比路线分化（PFLOP/s，打破 1:2:4）[4]", fill_color=ACCENT_ORANGE, font_size=11.5)

    t_v = s3.shapes.add_table(10, 6, Inches(6.80), Inches(1.50), Inches(6.03), Inches(2.68)).table
    v_widths = [0.86, 1.40, 0.85, 0.92, 0.92, 1.08]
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
    style_table(t_v, v_widths, v_headers, v_rows, header_bg=DARK_PURPLE, font_size=9.6, highlight_rows={1, 2, 4, 6, 8})
    # Merge vendor cells cleanly & highlight non-1:2:4 ratios in orange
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

    add_textbox(s3, 6.80, 4.20, 6.03, 0.22, [("注：稠密矩阵峰值(PFLOP/s)，配比按各芯片 BF16 归一化；† 表示公开路线图目标。", "", TEXT_MUTED, 8.8)])
    add_textbox(s3, 6.82, 4.44, 6.00, 1.92, [
        ("• 传统位宽反比（1:2:4）：", "B200、MI355X、Trainium2、Ascend 950PR 按位宽反比配置 BF16:FP8:FP4 算力。"),
        ("• 厂商配比显著分化：", "硬件 1~3 年迭代需前瞻押注低精度需求：B300 走向 1:2:6，960PR 规划 1:2:8，Trainium3 选 1:4:4，Rubin/MI455X 转向 1:4:8，尚未收敛。", ACCENT_ORANGE),
        ("• 核心挑战：", "不同配比需付出多少面积与功耗成本？在预算约束下，如何面向应用场景量化选定算力配比？", PURPLE),
    ], default_size=11.4, line_spacing=1.16)

    add_bottom_banner(s3, "模型与硬件迭代周期错配，亟需解决“支持多精度的硬件计算单元复用”与“多精度算力配比成本-收益量化权衡”。", "研究动机：")

    # =========================================================================
    # SLIDE 4: 一、研究背景与意义 (2/2) — 张量计算核心(DP)、微缩放数值格式与课题路线
    # =========================================================================
    s4 = prs.slides.add_slide(layout_title_only)
    set_slide_title(s4, "张量计算核心、微缩放数值格式体系与课题总体路线")
    add_section_pill(s4, "一、研究背景与意义")

    # Top-Left (FIRST): Tensor Core / Cube <-> Dot-Product Unit (DP) Bridge
    add_card(s4, 0.35, 0.95, 7.65, 1.56, fill_color=LIGHT_BLUE, border_color=ACCENT_BLUE, radius=0.06, border_pt=1.1)
    add_tag_bar(s4, 0.48, 1.03, 7.39, 0.28, "1. 硬件切入点：张量计算单元 (Cube / Tensor Core) 与多精度点积单元 (DP) 的映射关系", fill_color=ACCENT_BLUE, font_size=10.6)
    add_picture_fit(s4, os.path.join(MEDIA_DIR, "image10.png"), 0.52, 1.37, 1.04, 0.86)
    add_picture_fit(s4, os.path.join(MEDIA_DIR, "image11.png"), 1.66, 1.39, 1.30, 0.82)
    add_textbox(s4, 0.46, 2.23, 1.14, 0.22, [("昇腾 Cube", "", TEXT_GRAY, 8.8)], align=PP_ALIGN.CENTER)
    add_textbox(s4, 1.62, 2.23, 1.38, 0.22, [("NVIDIA Tensor Core", "", TEXT_GRAY, 8.8)], align=PP_ALIGN.CENTER)
    add_textbox(s4, 3.06, 1.36, 4.84, 1.08, [
        ("• 阵列共性：", "主流 GPU/NPU 张量单元常以多精度点积单元(Dot-Product, DP)为基本核心构造 M×N 二维矩阵阵列（等效三维）。"),
        ("• 切入逻辑：", "调控单个 DP 的低精度算力配比即可撬动整个张量计算核的算力配比 → 聚焦多配比 DP 微架构与软硬件联合成本收益建模。", PURPLE),
    ], default_size=10.1, line_spacing=1.16)

    # Bottom-Left (SECOND): Ultra-HD Format bit layout table (image9.png)
    add_card(s4, 0.35, 2.61, 7.65, 3.79, fill_color=WHITE, border_color=BORDER_GRAY)
    add_tag_bar(s4, 0.50, 2.70, 5.10, 0.32, "2. 主流高精度与异构微缩放(MX/NVFP4/HiF4)格式体系 [2][5]", fill_color=PURPLE, font_size=11.2)
    add_picture_fit(s4, os.path.join(MEDIA_DIR, "image9.png"), 0.45, 3.05, 7.45, 3.28)

    # Right (THIRD): 4-Stage Overall Research Roadmap & Current Progress
    add_card(s4, 8.20, 0.95, 4.78, 5.45, fill_color=BG_LIGHT, border_color=BORDER_PURPLE, border_pt=1.2)
    add_tag_bar(s4, 8.35, 1.08, 4.48, 0.38, "3. 课题总体路线与中期进度（已完成 ~85%）", fill_color=DARK_PURPLE, font_size=12.0)

    stages = [
        ("阶段一：大模型多格式量化实证", "已完成 100%", ACCENT_GREEN, LIGHT_GREEN,
         "评估主流格式权重+激活量化精度掉点与存储压缩收益，确立硬件支持格式与多级 Scale 规格。"),
        ("阶段二：基线 1:2:4 多精度 DP 微架构", "已完成 95%", ACCENT_GREEN, LIGHT_GREEN,
         "提出 Lane-Group-DP 三层复用解耦架构，完成 B200 精度位宽扫描、K=16 并行度折中与同类对比。"),
        ("阶段三：11种非对称配比与 PPA", "已完成 95%", ACCENT_GREEN, LIGHT_GREEN,
         "在 Group 层按 K 维扩展低精度专用计算单元，完成 11 种配比面积与真实负载门级功耗剖析。"),
        ("阶段四：多模型联合 DSE 与论文撰写", "已完成 75%", ACCENT_BLUE, LIGHT_BLUE,
         "已完成 5 大架构双约束 DSE 选型分析；下一步补齐片上存储/带宽耦合与毕业论文撰写。"),
    ]
    y_cur = 1.60
    for title, badge, col, bg, desc in stages:
        add_card(s4, 8.35, y_cur, 4.48, 1.08, fill_color=bg, border_color=col, radius=0.08, border_pt=1.0)
        add_textbox(s4, 8.46, y_cur + 0.05, 3.10, 0.30, [(title, "", col, 11.8)], default_size=11.8)
        add_tag_bar(s4, 11.58, y_cur + 0.06, 1.15, 0.26, badge, fill_color=col, text_color=WHITE, font_size=9.5)
        add_textbox(s4, 8.46, y_cur + 0.36, 4.28, 0.68, [desc], default_size=10.5, default_color=TEXT_DARK, line_spacing=1.12)
        y_cur += 1.18

    add_bottom_banner(s4, "以张量计算单元的核心点积单元(DP)为切入点，兼顾多精度格式复用与多配比扩展，支撑后续软硬件成本-收益联合建模。", "阶段总览：")

    # =========================================================================
    # SLIDE 5: 二、研究内容与进展 (1/5) — 大模型多格式量化实证与硬件需求提取
    # =========================================================================
    s5 = prs.slides.add_slide(layout_title_only)
    set_slide_title(s5, "进展一：大模型多格式权重-激活量化收益与精度边界分析")
    add_section_pill(s5, "二、研究内容与进展")

    # Top-left: Native PowerPoint Table — Updated Qwen3 W+A Quantization (with INT8 added!)
    add_tag_bar(s5, 0.35, 0.94, 7.25, 0.34, "表 1  Qwen3 系列模型权重与激活双量化效果 [1]", fill_color=DARK_PURPLE, font_size=11.5)
    tq = s5.shapes.add_table(12, 7, Inches(0.35), Inches(1.32), Inches(7.25), Inches(3.26)).table
    q_widths = [1.85, 0.85, 0.95, 0.85, 0.95, 0.85, 0.95]
    for ci, w in enumerate(q_widths):
        tq.columns[ci].width = Inches(w)

    # 2-row merged header
    tq.cell(0, 0).merge(tq.cell(1, 0))
    tq.cell(0, 1).merge(tq.cell(0, 2))
    tq.cell(0, 3).merge(tq.cell(0, 4))
    tq.cell(0, 5).merge(tq.cell(0, 6))
    format_cell_text(tq.cell(0, 0), "量化格式", font_size=10.0, bold=True, color=WHITE, align=PP_ALIGN.CENTER, bg=PURPLE)
    format_cell_text(tq.cell(0, 1), "Qwen3-4B", font_size=10.0, bold=True, color=WHITE, align=PP_ALIGN.CENTER, bg=PURPLE)
    format_cell_text(tq.cell(0, 3), "Qwen3-8B", font_size=10.0, bold=True, color=WHITE, align=PP_ALIGN.CENTER, bg=PURPLE)
    format_cell_text(tq.cell(0, 5), "Qwen3-14B", font_size=10.0, bold=True, color=WHITE, align=PP_ALIGN.CENTER, bg=PURPLE)
    for ci in range(7):
        set_cell_border(tq.cell(0, ci), top=(1.2, "551A64"), bottom=(0.5, "D3B3DA"))
    sub_hdrs = ["", "PPL", "准确率(%)", "PPL", "准确率(%)", "PPL", "准确率(%)"]
    for ci in range(1, 7):
        format_cell_text(tq.cell(1, ci), sub_hdrs[ci], font_size=9.5, bold=True, color=WHITE, align=PP_ALIGN.CENTER, bg=DARK_PURPLE)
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
        vals = row[:7]
        custom_bg = row[7]
        bg = custom_bg if custom_bg is not None else (WHITE if ri % 2 == 0 else BG_LIGHT)
        b_bot = (1.2, "551A64") if ri == len(q_rows) + 1 else (0.4, "DCE0E6")
        for ci, v in enumerate(vals):
            is_bad = (vals[0] == "MXFP4" and ci in (2, 4, 6))
            is_key = (vals[0] in ("NVFP4", "HiF4", "MXFP6 E2M3", "INT8 (Per-Tok/Ch)") and ci == 0)
            col = ACCENT_ORANGE if is_bad else (PURPLE if is_key else TEXT_DARK)
            format_cell_text(
                tq.cell(ri, ci), v,
                font_size=9.5,
                bold=(ci == 0 or is_bad),
                color=col,
                align=PP_ALIGN.LEFT if ci == 0 else PP_ALIGN.CENTER,
                bg=bg
            )
            set_cell_border(tq.cell(ri, ci), top=None, bottom=b_bot)

    # Bottom-left: Compact Storage Compression Table (with real Scale overhead!)
    tbl_shape = s5.shapes.add_table(5, 5, Inches(0.35), Inches(4.70), Inches(7.25), Inches(1.70))
    style_table(
        tbl_shape.table,
        col_widths=[1.85, 1.15, 1.35, 1.45, 1.45],
        headers=["数值格式档位", "块大小", "含Scale有效位宽", "显存压缩比", "14B权重占用"],
        rows=[
            ["BF16 (高精度基准)", "-", "16.00 bit", "1.00×", "~28.0 GB"],
            ["MXFP8 / INT8", "32 / Ch", "8.25 / 8.00 bit", "1.94× / 2.0×", "~14.4 GB"],
            ["MXFP6 (E2M3/E3M2)", "32", "6.25 bit", "2.56×", "~10.9 GB"],
            ["NVFP4 / HiF4 (vs MXFP4)", "16 / 64 (32)", "4.50 bit (4.25b)", "3.56× (3.76×)", "~7.9 GB (单卡可放)"],
        ],
        font_size=10.5,
        highlight_rows={3}
    )

    # Right column: 3 Hardware Design Constraints Extracted
    add_card(s5, 7.80, 0.95, 5.18, 5.45, fill_color=BG_LIGHT, border_color=BORDER_PURPLE, border_pt=1.2)
    add_tag_bar(s5, 7.95, 1.08, 4.88, 0.38, "量化收益-精度权衡导出的核心结论", fill_color=PURPLE, font_size=12.5)

    findings = [
        ("1. 4-bit 必须原生支持多级细粒度缩放", ACCENT_ORANGE, LIGHT_ORANGE,
         "• 裸 MXFP4 在 4B/8B/14B 上准确率大幅下跌 5.3%–7.8%；\n• NVFP4 与 HiF4 仅增加 +0.25 bit 缩放开销，即可将 8B/14B 精度挽回至距 BF16 仅 0.9%–2.0%，硬件必须原生支持多级细粒度缩放以提升 FP4 收益。"),
        ("2. 8/6-bit 推理优选 MXFP8 E4M3 与 MXFP6 E2M3", ACCENT_GREEN, LIGHT_GREEN,
         "• 8-bit 中 MXFP8 E4M3 精度最接近 BF16（仅掉点 0.09%–0.34%）；\n• MXFP6 E2M3 呈现极高性价比，精度逼近 E4M3（14B: 78.11% vs 78.26%）且再省 24% 显存 → 推理场景应优先支持 E4M3 / E2M3。"),
        ("3. 模型越大对 FP4 越友好，高低精度共存驱动配比", PURPLE, LIGHT_PURPLE,
         "• 随模型参数增大（4B→14B），线性层 FP4 量化掉点显著收窄，未来低精度应用将愈发普遍；但本实验仅对线性层伪量化，Attention 等敏感层仍依赖高精度 → 高低精度长期共存，驱动非对称配比设计。"),
    ]
    yc = 1.56
    for title, col, bg, body in findings:
        h_box = 1.52 if title.startswith("1.") else (1.50 if title.startswith("2.") else 1.60)
        add_card(s5, 7.95, yc, 4.88, h_box, fill_color=bg, border_color=col, radius=0.06)
        add_textbox(s5, 8.07, yc + 0.05, 4.65, 0.28, [(title, "", col, 11.6)])
        add_textbox(s5, 8.07, yc + 0.33, 4.65, h_box - 0.36, [body], default_size=10.3, line_spacing=1.15)
        yc += h_box + 0.09

    add_bottom_banner(s5, "需原生支持 NVFP4/HiF4 与 E4M3/E2M3；大参数下线性层 FP4 掉点收窄但敏感层仍需高精度，高低精度共存驱动配比设计。")

    # =========================================================================
    # SLIDE 6: 二、研究内容与进展 (2/5) — 高复用多精度基线(1:2:4) DP 微架构
    # =========================================================================
    s6 = prs.slides.add_slide(layout_title_only)
    set_slide_title(s6, "进展二：高复用、可扩展的 Lane-Group-DP 三层点积微架构")
    add_section_pill(s6, "二、研究内容与进展")

    # Left: Latest Updated DP_architecture_1:2:4.png (dp_top: T8H16Q32E64)
    add_card(s6, 0.35, 0.95, 5.45, 5.45, fill_color=WHITE, border_color=BORDER_GRAY)
    add_picture_fit(s6, FIG_DP_ARCH, 0.45, 1.00, 5.25, 5.35)

    # Right: 3 Core Microarchitecture Innovations (aligned with latest dp_top RTL)
    add_card(s6, 6.00, 0.95, 6.98, 5.45, fill_color=WHITE, border_color=BORDER_GRAY)
    add_tag_bar(s6, 6.18, 1.08, 6.62, 0.38, "基线 1:2:4 (dp_top: T8H16Q32E64) 三大微架构亮点", fill_color=PURPLE, font_size=13)

    arch_pts = [
        ("① 全谱系 9 种格式的高效电路复用（Lane: T1H2Q4E8）", PURPLE, LIGHT_PURPLE,
         "• 单 DP 原生支持 TF32(8)、FP16/BF16(16)、MXFP8/6 & INT8(32)、MXFP4/NVFP4/HiF4(64) 并行计算（8 级流水，II=1）；\n• Lane 层采用 HH(8×8)/HL(8×4)/LH(4×8)/LL(4×4) 尾数乘拆分复用与 27b 共享对齐移位器，FP4/INT 旁路直通 CSA+CPA 树，消除冗余面积。"),
        ("② 异构多级 Scale 通路的低开销融合（Group: T2H4Q8E16）", ACCENT_GREEN, LIGHT_GREEN,
         "• Scale Unpacker 并行完成两级指数相加与尾数相乘(U8)，经 Anchor Recompute 计算组锚点；HiF4 二级微指数 e_s2 在 Lane 级累加输出前直接融合；\n• Group 层集成 Sign-Magnitude → U14×U8 Man.MUL → U30/U22 MUX → LZD → compare_exp，无缝兼容 NVFP4(E4M3) 与 HiF4(UE6M2)。"),
        ("③ 分层对齐解耦 —— 赋能配比灵活扩展（DP 后端）", ACCENT_ORANGE, LIGHT_ORANGE,
         "• 区别于单级扁平 FDA（所有乘积与 C 同级比指数，改配比即需重构全局移位树）；\n• 将局部点积（Group 输出 SoP）与后端累加（36b 单/双向移位 + 3:2/4:2 CSA + S40 CPA + INT32/FP32 归一舍入）解耦：既防大 C 吞噬小乘积，又支持在 Group 层插拔式增减低精度单元、共用后端！"),
    ]
    yc = 1.60
    for title, col, bg, body in arch_pts:
        h_box = 1.48 if "③" not in title else 1.62
        add_card(s6, 6.18, yc, 6.62, h_box, fill_color=bg, border_color=col, radius=0.06)
        add_textbox(s6, 6.32, yc + 0.06, 6.35, 0.30, [(title, "", col, 12.6)])
        add_textbox(s6, 6.32, yc + 0.36, 6.35, h_box - 0.40, [body], default_size=11.1, line_spacing=1.18)
        yc += h_box + 0.12

    add_bottom_banner(s6, "Lane-Group-DP 三层解耦架构兼顾了 9 种异构格式的高资源复用与后续低精度算力配比的低侵入式扩展能力。")

    # =========================================================================
    # SLIDE 7: 二、研究内容与进展 (3/5) — 精度位宽扫描、并行度折中与同类点积单元 PPA 对比
    # =========================================================================
    s7 = prs.slides.add_slide(layout_title_only)
    set_slide_title(s7, "进展二：精度位宽扫描、基础并行度折中与同类点积单元 PPA 对比")
    add_section_pill(s7, "二、研究内容与进展")

    # Left Column (x=0.35, w=5.85, h=5.50): 1. Precision Width Sweep vs NVIDIA B200 (Detailed!)
    add_card(s7, 0.35, 0.94, 5.85, 5.50, fill_color=WHITE, border_color=ACCENT_GREEN, border_pt=1.2)
    add_tag_bar(s7, 0.46, 1.04, 5.63, 0.32, "1. 两级移位位宽精度扫描（对标 NVIDIA B200 精度水平）", fill_color=ACCENT_GREEN, font_size=10.8)
    add_picture_fit(s7, FIG_WIDTH_SWEEP, 0.46, 1.40, 5.63, 1.80)
    add_textbox(s7, 0.46, 3.24, 5.63, 3.14, [
        ("• Golden 基准 MPFR：", "将全部 9 种格式及多级 Scale 无损解码为精确二进有理数 M×2^E，中间 0 舍入误差累加，仅在最终输出做 FP32 RNE 舍入。"),
        ("• 测试数据：", "11 格式 308,500 笔点积（含 Qwen3-8B 真实切片），256b MPFR→FP32 为数学真值，实测 NVIDIA B200 为标尺；覆盖 ① 真实大模型负载；② 常规与次正规数；③ 极端数值压力（正负相消、大数吃小数、宽跨度块缩放）；④ IEEE-754 特殊值。"),
        ("• ULP 定义：", "IEEE-754 有序整数格点距离 data_ULP = |ord(y_DUT)−ord(y_ref)|，Hit@1ULP 为各压测分桶下 data_ULP ≤ 1 占比。"),
        ("• S3 = 27 bit (F=25)：", "65/65 非 FP4 浮点桶全过（min ΔHit@1ULP=0.0%，Qwen3-8B 达 99.88%–100%，优于 B200 99.07%–99.85%），与 MMA-Sim [3] 对 Blackwell 逆向精度一致。", ACCENT_GREEN),
        ("• S6 = 36 bit (MXFP4 F=26, NVFP4/HiF4 F=24)：", "MXFP4/NVFP4 首次达成不低于 B200 的 0.0% 零劣化；INT8 逐位精确（0 mismatch）。", PURPLE),
    ], default_size=9.1, line_spacing=1.13)

    # Top-Right (x=6.36, y=0.94, w=6.62, h=2.45): 2. Base Parallelism Trade-off (K_BF16 = 16, Detailed!)
    add_card(s7, 6.36, 0.94, 6.62, 2.45, fill_color=WHITE, border_color=BORDER_PURPLE, border_pt=1.1)
    add_tag_bar(s7, 6.48, 1.03, 6.38, 0.30, "2. 资源复用的基础并行度折中（选型 K_BF16 = 16）", fill_color=PURPLE, font_size=10.8)
    add_picture_fit(s7, FIG_DIMK_EFF, 6.46, 1.38, 3.04, 1.94)
    add_textbox(s7, 9.54, 1.37, 3.36, 1.98, [
        ("• 后端摊薄红利（K=4→16）：", "共用 C 路径、全局对齐与 FP32 输出，单位并行度面积降 9.56%（956.7→865.2 µm²/MAC），面效升至 2.312 TFLOPS/mm²。", PURPLE),
        ("• 收益饱和与时序违例（K=32/64）：", "K=32 新增对齐与累加开销抵消摊薄，面效持平（2.303）；K=64 在 1 GHz setup 违例（−63.9 ps）无法收敛。", ACCENT_ORANGE),
        ("• 确立基线边界：", "定型 K_BF16=16，构建 TF32:BF16:FP8:FP4 = 8:16:32:64 多精度基线。"),
    ], default_size=8.9, line_spacing=1.14)

    # Bottom-Right (x=6.36, y=3.49, w=6.62, h=2.95): 3. Related Multi-Precision DP PPA Comparison (5 cols, Full-Format Only!)
    add_card(s7, 6.36, 3.49, 6.62, 2.95, fill_color=WHITE, border_color=ACCENT_BLUE, border_pt=1.1)
    add_tag_bar(s7, 6.48, 3.58, 6.38, 0.30, "3. 同类多精度点积单元 PPA 横向对比（全格式基线，含工艺归一化）", fill_color=ACCENT_BLUE, font_size=10.5)
    t_cmp = s7.shapes.add_table(6, 5, Inches(6.46), Inches(3.93), Inches(6.42), Inches(2.14)).table
    cmp_widths = [1.14, 1.56, 1.24, 1.16, 1.32]
    cmp_headers = ["指标", "Ten-Four v3 [6]\n(原始 | 14nm‡)", "TransDot [7]", "MiniFloats [8]", "本文\n(DP-Puzzle)"]
    cmp_rows = [
        ["工艺 / 电压", "7nm(0.7V) | 14nm‡", "12nm / 0.8V", "12nm / 0.8V", "12nm / 0.7V"],
        ["频率 (GHz)", "1.58 | 1.40", "1.00", "1.26", "1.20"],
        ["面积 (µm²)", "4,650 | 33,800", "≈6,000", "19,000", "14,277"],
        ["能效\n(TFLOPS/W)", "Peak 2.77* | 1.60*", "FP16:0.56  FP8:1.19\nFP4:2.44", "FP16:0.82†\nFP8:1.63", "BF16:2.45  MXFP8:4.49\nMXFP4:11.99"],
        ["面效\n(TFLOPS/mm²)", "BF16/FP16: 5.42 | 0.66\nFP8/BF8: 10.84 | 1.32", "FP16:0.67  FP8:1.33\nFP4:2.67", "FP16:0.53\nFP8:1.06", "BF16:2.69  MXFP8:5.38\nMXFP4:10.76"],
    ]
    style_table(t_cmp, cmp_widths, cmp_headers, cmp_rows, header_bg=DARK_PURPLE, font_size=8.0, highlight_rows={3, 4})
    # Highlight our column (col 4) cleanly
    for ri in range(1, 6):
        cell = t_cmp.cell(ri, 4)
        if ri not in (4, 5):
            cell.fill.solid()
            cell.fill.fore_color.rgb = LIGHT_PURPLE
        for p in cell.text_frame.paragraphs:
            for run in p.runs:
                run.font.bold = True
                if ri in (4, 5):
                    run.font.color.rgb = PURPLE
    add_textbox(s7, 6.46, 6.10, 6.42, 0.30, [
        ("注：‡ 经 DeepScaleTool 将 Ten-Four 由 7nm 缩放至 14nm（近似 12nm）以便跨工艺对比；* 原文仅报峰值能效；† 引自 MPICC。", "", TEXT_MUTED, 7.6)
    ], default_size=7.6)

    add_bottom_banner(s7, "锁定 S3=27b / S6=36b 达不低于 B200 精度并定型 K=16；12nm 近似同工艺下本文能效与面效均显著领先同类多精度点积单元。")

    # =========================================================================
    # SLIDE 8: 二、研究内容与进展 (4/6) — 低精度专用计算单元与 K 维可扩展 DP 架构
    # =========================================================================
    s8_ext = prs.slides.add_slide(layout_title_only)
    set_slide_title(s8_ext, "进展三：低精度专用计算单元与 K 维可扩展后端自适应机制")
    add_section_pill(s8_ext, "二、研究内容与进展")

    # Top row: 3 dedicated low-precision Group diagrams (latest assets)
    grp_specs = [
        (0.35, FIG_E64_GRP,    "1. E_class 专用组 (T0H0Q0E16)", "纯 FP4 单元：裁剪 S3 移位器，仅留 4×4 乘加与多级 Scale", ACCENT_ORANGE),
        (4.62, FIG_Q32E64_GRP, "2. QE_class 专用组 (T0H0Q8E16)", "FP8/6 + FP4 复用：保留 Q 移位器与 FP4 旁路路径", PURPLE),
        (8.89, FIG_Q32_GRP,    "3. Q_class 专用组 (T0H0Q8E0)",  "纯 FP8/6 单元：裁剪 FP4 加法树与尾数缩放，专提 Q 算力", ACCENT_BLUE),
    ]
    for gx, gimg, gtitle, gsub, gcol in grp_specs:
        add_card(s8_ext, gx, 0.94, 4.09, 3.06, fill_color=WHITE, border_color=gcol, border_pt=1.1)
        add_tag_bar(s8_ext, gx + 0.12, 1.03, 3.85, 0.30, gtitle, fill_color=gcol, text_color=WHITE, font_size=10.8)
        add_picture_fit(s8_ext, gimg, gx + 0.10, 1.38, 3.89, 2.26)
        add_textbox(s8_ext, gx + 0.10, 3.66, 3.89, 0.30, [gsub], default_size=9.5, default_color=TEXT_GRAY, align=PP_ALIGN.CENTER)

    # Bottom row: 3 Backend S6/S7 Adaptive Scaling Cards (clean hardware prose, no raw RTL signal names!)
    be_specs = [
        (0.35, "4. K 维拼接扩容与 S6 平衡树最大指数规约", PURPLE, LIGHT_PURPLE, [
            ("• K 维灵活变配比：", "保持 4 个基础组（1:2:4）不变，沿点积归约维 K 插件式增配 E / QE / Q 专用低精度组，即可无缝拼接构成全部 11 种非对称配比。"),
            ("• 掩码屏蔽与树形比较：", "按当前工作精度自动屏蔽未参与计算的空闲扩展组，统一经平衡二叉比较树（对数级延迟）规约各有效组的最大锚点指数，并在寄存器侧门控隔离空闲支路。"),
        ]),
        (4.62, "5. S5/S6 合并净移位对齐与反码延迟进位", ACCENT_GREEN, LIGHT_GREEN, [
            ("• 两级移位合一：", "各组仅通过前导零检测（LZD）修正有效指数而不立即移位，将“规格化左移 + 全局对齐右移”合并为 S6 单级 36-bit 净移位，节省 1 级桶形移位器。"),
            ("• 特化与延迟进位：", "累加项 C 路径特化为单向 24-bit 右移；原码转补码阶段仅做按位取反，将补码“+1”进位汇总后延后至 S7 累加树吸收，缩短多组汇聚关键路径。"),
        ]),
        (8.89, "6. S7 平衡 CSA 压缩树与单一 CPA 收尾", ACCENT_BLUE, LIGHT_BLUE, [
            ("• 同步位宽与树形扩展：", "累加项数随扩展组数同步增至 N+1（含延迟进位），符号扩展防溢出，最高支持 16 组输出与累加项 C 并行汇聚。"),
            ("• 平衡压缩与唯一 CPA：", "自动例化多层 4:2 / 3:2 CSA 压缩树压成 2 行，无论低精度 K 维如何扩展，后端始终仅保留唯一 1 个 CPA 与 FP32 规格化舍入模块。"),
        ]),
    ]
    for bx, btitle, bcol, bbg, blines in be_specs:
        add_card(s8_ext, bx, 4.14, 4.09, 2.30, fill_color=bbg, border_color=bcol, radius=0.06, border_pt=1.1)
        add_tag_bar(s8_ext, bx + 0.12, 4.24, 3.85, 0.32, btitle, fill_color=bcol, text_color=WHITE, font_size=10.3)
        add_textbox(s8_ext, bx + 0.14, 4.60, 3.81, 1.78, blines, default_size=9.7, line_spacing=1.15)

    add_bottom_banner(s8_ext, "在归约维 K 参数化拼接 BASE/QE/Q/E 四类 Group (4~16 组) 并联动 S6/S7 自适应后端，一套统一核芯即可生成全部 11 种算力配比。")

    # =========================================================================
    # SLIDE 9: 二、研究内容与进展 (5/6) — 11种非对称算力配比实现与 PPA 评估
    # =========================================================================
    s8 = prs.slides.add_slide(layout_title_only)
    set_slide_title(s8, "进展三：11种非对称算力配比点积单元硬件实现与 PPA 综合评估")
    add_section_pill(s8, "二、研究内容与进展")

    # Top explanation bar
    add_card(s8, 0.35, 0.94, 12.63, 0.62, fill_color=BG_LIGHT, border_color=BORDER_GRAY, radius=0.10)
    add_textbox(s8, 0.50, 1.02, 12.35, 0.48, [
        ("11 种配比同工况评估：", "在 N12 TT / 0.7V / 85°C / 1.00 GHz / ICG 开启下，保持 1:2:4 基础组不变，沿 K 维增配 MXFP4 / MXFP8 专用组覆盖 1:2:4 至 1:8:16 共 11 种配比，完成 DC 综合与真实负载门级功耗评估。（H: BF16，Q: MXFP8，E: MXFP4）", PURPLE, 11.6)
    ], default_size=11.6, line_spacing=1.12)

    # Center Hero Image: Latest 11-Ratio Area & Power Bar Chart
    add_card(s8, 0.35, 1.66, 12.63, 3.56, fill_color=WHITE, border_color=BORDER_PURPLE, border_pt=1.2)
    add_picture_fit(s8, FIG_11_RATIOS, 0.48, 1.71, 12.38, 3.45)

    # Bottom 5 KPI Highlight Cards: Area Efficiency (面效) + Energy Efficiency (能效) + Power (功耗) vs 1:2:4!
    kpis = [
        ("1:2:6 (对标 B300)", "+17.1% 面积 → 1.5× FP4", "FP4 面效 +28.1% | 能效 +16.6%", "FP4 功耗 1.29× (13.2 mW)", PURPLE, LIGHT_PURPLE),
        ("1:2:8 (对标 960PR)", "+32.7% 面积 → 2.0× FP4", "FP4 面效 +50.7% | 能效 +29.2%", "FP4 功耗 1.55× (15.9 mW)", ACCENT_ORANGE, LIGHT_ORANGE),
        ("1:4:4 (对标 Trainium3)", "+45.3% 面积 → 2.0× FP8", "FP8 面效 +37.7% | 能效 +14.7%", "FP8 功耗 1.74× (24.3 mW)", DARK_PURPLE, LIGHT_PURPLE),
        ("1:4:8 (对标 Rubin/MI455)", "+67.7% 面积 → 双 2×", "双面效 +19.3% | 能效 +9.8%/+11.9%", "FP8 1.82× | FP4 1.79× 功耗", ACCENT_BLUE, LIGHT_BLUE),
        ("4× 扩容：FP8 vs FP4", "1:8:4 vs 1:2:16 (双 4×)", "面效 +63.7%/+95.7% | 能效 +20.6%/+45.7%", "功耗 3.32×(46.2mW) vs 2.75×(28.2mW)", ACCENT_GREEN, LIGHT_GREEN),
    ]
    xk = 0.35
    card_w = 2.42
    gap_w = 0.1325
    for k_title, k_main, k_eff, k_pwr, col, bg in kpis:
        add_card(s8, xk, 5.32, card_w, 1.15, fill_color=bg, border_color=col, radius=0.08, border_pt=1.2)
        add_textbox(s8, xk + 0.04, 5.36, card_w - 0.08, 0.24, [(k_title, "", col, 10.0)], align=PP_ALIGN.CENTER)
        add_textbox(s8, xk + 0.04, 5.60, card_w - 0.08, 0.26, [(k_main, "", TEXT_DARK, 10.2)], align=PP_ALIGN.CENTER)
        add_textbox(s8, xk + 0.02, 5.88, card_w - 0.04, 0.26, [k_eff], default_size=7.4 if "+95.7%" in k_eff else 8.4, default_color=PURPLE, align=PP_ALIGN.CENTER)
        add_textbox(s8, xk + 0.02, 6.14, card_w - 0.04, 0.26, [k_pwr], default_size=7.8 if "46.2mW" in k_pwr else 8.5, default_color=TEXT_GRAY, align=PP_ALIGN.CENTER)
        xk += card_w + gap_w

    add_bottom_banner(s8, "基于后端复用，低精度扩容带来面效与能效双提升；但 4× FP8 功耗达 46.2 mW（高于 4× FP4 的 28.2 mW），门控有效隔离高精度。")

    # =========================================================================
    # SLIDE 10: 二、研究内容与进展 — 进展四(1/3)：双约束有效算力建模与暗硅截断
    # =========================================================================
    s_dse1 = prs.slides.add_slide(layout_title_only)
    set_slide_title(s_dse1, "进展四（1/3）：芯片级面积-功耗双约束建模与暗硅截断效应")
    add_section_pill(s_dse1, "二、研究内容与进展")

    # Left Column: 3-Step Area + Power Budget Modeling Formulas
    add_card(s_dse1, 0.35, 0.95, 4.42, 5.48, fill_color=BG_LIGHT, border_color=BORDER_PURPLE, border_pt=1.2)
    add_tag_bar(s_dse1, 0.48, 1.07, 4.16, 0.34, "面积 + 功耗双约束有效算力建模方法", fill_color=DARK_PURPLE, font_size=11.4)
    add_textbox(s_dse1, 0.48, 1.46, 4.16, 0.56, [
        ("基线锚点：", "1:2:4 (N₀=36 核, 每核 4×8×8=256 DP, f=1 GHz, II=1；参考点 α=32.7%, β=1.0)。", TEXT_DARK, 9.8)
    ], default_size=9.8, line_spacing=1.15)

    f_cards = [
        ("1. 等面积约束 → 物理核数 N_phys", PURPLE, LIGHT_PURPLE,
         "N_phys,j(α) = ⌊ N₀ / (1 + α·(r_j − 1)) ⌋",
         "α 为基线阵列占单核面积比，r_j = A_j / A_base，外围逻辑与存储固定。"),
        ("2. 等功耗约束 → 精度开启核数 N_act", ACCENT_ORANGE, LIGHT_ORANGE,
         "P_budget(β) = β · N₀ · D · max_p(P_on,base,p)\nN_act,j,p = min(N_phys,j , ⌊ (P_budget/D − N_phys,j·P_idle,j) / (P_on,j,p − P_idle,j) ⌋)",
         "扣除静态空闲功耗 P_idle,j；当 N_act < N_phys 即发生功耗墙暗硅截断。"),
        ("3. 芯片真实有效算力 R_j,p", ACCENT_BLUE, LIGHT_BLUE,
         "R_j,p(α,β) = N_act,j,p · D · K_native,j,p · (2f / II)",
         "定频限核与全核降频在定压下等价，零电压曲线外推误差。"),
    ]
    yf = 2.06
    for ftitle, fcol, fbg, fexpr, fdesc in f_cards:
        fh = 1.56 if "2." in ftitle else 1.28
        add_card(s_dse1, 0.48, yf, 4.16, fh, fill_color=fbg, border_color=fcol, radius=0.06, border_pt=1.0)
        add_textbox(s_dse1, 0.57, yf + 0.05, 3.98, 0.26, [(ftitle, "", fcol, 10.4)])
        add_textbox(s_dse1, 0.57, yf + 0.32, 3.98, fh - 0.68, [(fexpr, "", TEXT_DARK, 9.5)], default_size=9.5, line_spacing=1.16)
        add_textbox(s_dse1, 0.57, yf + fh - 0.40, 3.98, 0.36, [fdesc], default_size=9.0, default_color=TEXT_GRAY, line_spacing=1.08)
        yf += fh + 0.12

    # Right Column: Hero Fig 1 (Dark Silicon + Ideal Dashed vs Capped Solid Throughput)
    add_card(s_dse1, 4.92, 0.95, 8.06, 5.48, fill_color=WHITE, border_color=BORDER_PURPLE, border_pt=1.2)
    add_tag_bar(s_dse1, 5.06, 1.07, 7.78, 0.34, "参考预算 (α=32.7%, β=1.0) 下暗硅限核与“理想算力 vs 功耗墙实际算力”对比", fill_color=PURPLE, font_size=11.0)
    add_picture_fit(s_dse1, FIG_DSE_BUDGET, 5.02, 1.48, 7.86, 3.82)
    add_textbox(s_dse1, 5.06, 5.36, 7.78, 1.00, [
        ("• 震撼的功耗墙截断：", "浅色虚线柱为“仅受面积约束的理想算力”，深色实心柱为“叠加功耗墙的实际算力”——1:8:16 理想 MXFP8/MXFP4 均达 2.33×，被功耗墙直接砍成 1.11× 与 1.56×（FP8 仅开 10 核）；1:2:16 理想 FP4 2.89× 被砍至 1.89×。", ACCENT_ORANGE),
        ("• 高效无暗硅区：", "1:2:8 几近零暗硅（32/32/31 核），以极小高精度代价换取 1.72× 真实 MXFP4 算力；1:4:8 同步提升 FP8 (1.06×) 与 FP4 (1.50×)。", PURPLE),
    ], default_size=9.5, line_spacing=1.15)

    add_bottom_banner(s_dse1, "忽视功耗墙的“纸面理想算力”严重高估宽配比收益：1:8:16 实际 FP8/FP4 有效算力仅 1.11×/1.56×，且使 BF16 暴跌至 0.58×。", "核心洞察：")

    # =========================================================================
    # SLIDE 11: 二、研究内容与进展 — 进展四(2/3)：多模型负载建模、P0–P5 迁移与热力图
    # =========================================================================
    s_dse2 = prs.slides.add_slide(layout_title_only)
    set_slide_title(s_dse2, "进展四（2/3）：多模型负载建模、P0–P5 迁移与无偏分场景热力图")
    add_section_pill(s_dse2, "二、研究内容与进展")

    # Top-Left: Declarative Model JSON + Real Agent Trace + Unbiased Metrics
    add_card(s_dse2, 0.35, 0.94, 6.22, 1.72, fill_color=BG_LIGHT, border_color=BORDER_PURPLE, radius=0.06, border_pt=1.1)
    add_tag_bar(s_dse2, 0.47, 1.02, 5.98, 0.28, "通用模型 JSON 模板 + 真实 Agent Trace + 无偏评价体系", fill_color=DARK_PURPLE, font_size=10.4)
    add_textbox(s_dse2, 0.47, 1.34, 5.98, 1.28, [
        ("• 声明式模型抽象：", "按 5 类标准角色（ffn_routed / ffn_shared / attn_proj / attn_core / head_ctrl）用轻量 JSON 描述 5 大代表架构（11 项模板误差仅 −3.9%）。"),
        ("• 真实 Trace 加权：", "采集 2,047 条 Agent 首次请求 Prefill 长度分布（1K–1M 共 11 档）加权计算期望耗时 T̄_j(s)。"),
        ("• 去等权偏见指标：", "引入几何平均 GM、近期 P0–P4 最大遗憾 R4% 与全周期 P0–P5 最大遗憾 R5%（越低越稳健）。", PURPLE),
    ], default_size=9.0, line_spacing=1.14)

    # Top-Right: Compact P0-P5 Monotonic Migration Table
    add_card(s_dse2, 6.72, 0.94, 6.26, 1.72, fill_color=WHITE, border_color=BORDER_GRAY, radius=0.06)
    add_tag_bar(s_dse2, 6.84, 1.02, 6.02, 0.28, "跨模型统一的 P0–P5 六阶段单调递进量化迁移范式", fill_color=PURPLE, font_size=10.4)
    tm = s_dse2.shapes.add_table(7, 5, Inches(6.82), Inches(1.33), Inches(6.06), Inches(1.26)).table
    style_table(
        tm, [0.58, 1.18, 1.02, 1.06, 2.22],
        ["阶段", "FFN(R/S)", "Attn投影", "Attn核心", "对应量化部署演进阶段"],
        [
            ["P0", "原生", "原生", "原生", "模型官方原生发布状态"],
            ["P1", "FP8",  "FP8",  "原生", "主流稳健 FP8（线性层 FP8）"],
            ["P2", "FP8",  "FP8",  "FP8",  "全 FP8 推理（含 FP8 注意力）"],
            ["P3", "FP4",  "FP8",  "FP8",  "混合 FP4（前馈层先上 FP4）"],
            ["P4", "FP4",  "FP4",  "FP8",  "全线性层 FP4 + 注意力 FP8（近期终局）"],
            ["P5", "FP4",  "FP4",  "FP4",  "主注意力微缩放 FP4（远期极限）"],
        ],
        header_bg=DARK_PURPLE, font_size=7.6, highlight_rows={4}
    )

    # Bottom Hero: Fig 4 (3 Representative Models Heatmap + Unified GM / R4% / R5%)
    add_card(s_dse2, 0.35, 2.74, 12.63, 3.72, fill_color=WHITE, border_color=ACCENT_BLUE, border_pt=1.2)
    add_picture_fit(s_dse2, FIG_DSE_HEATMAP, 0.46, 2.79, 12.41, 3.62)

    add_bottom_banner(s_dse2, "Qwen4 上 1:4:8 拿下 GM(1.08×)/R4%(15%)/R5%(15%) 三料最优；DeepSeek 上 1:4:8 近期遗憾仅 8%；FP8 辅助算子封杀纯偏 FP4。")

    # =========================================================================
    # SLIDE 12: 二、研究内容与进展 — 进展四(3/3)：战略帕累托前沿与 5 大模型预算相图
    # =========================================================================
    s_dse3 = prs.slides.add_slide(layout_title_only)
    set_slide_title(s_dse3, "进展四（3/3）：芯片战略帕累托前沿与 5 大模型 (α, β) 预算相图")
    add_section_pill(s_dse3, "二、研究内容与进展")

    # Top Row: Left Takeaway Card + Right Fig 2 (Pareto Strategy Frontier)
    add_card(s_dse3, 0.35, 0.94, 12.63, 2.74, fill_color=WHITE, border_color=ACCENT_GREEN, border_pt=1.1)
    add_tag_bar(s_dse3, 0.48, 1.02, 3.82, 0.28, "1. 战略帕累托前沿：均衡 vs 保底专精", fill_color=ACCENT_GREEN, font_size=10.2)
    add_textbox(s_dse3, 0.48, 1.36, 3.82, 2.24, [
        ("• 均衡抗风险 (* 星标)：", "1:4:8 在 Qwen4(R5%=15%) 与 Qwen3(R5%=21%) 稳居均衡第一，DeepSeek 全场景保底 0.99×。", PURPLE),
        ("• ≥90% 安全区专精(浅绿)：", "1:2:8 守住 90–92% 底线且在 DeepSeek 打出 1.51×/1.72× 领先；1:2:6 全模型保底 94–96%。", ACCENT_GREEN),
        ("• 80–90% 极致专精(浅橙)：", "1:2:12 以 81–83% 保底换取 1.83× 峰值；继续扩至 1:2:16 底线跌破 75%。", ACCENT_ORANGE),
    ], default_size=9.1, line_spacing=1.16)
    add_picture_fit(s_dse3, FIG_DSE_PARETO, 4.38, 1.00, 8.48, 2.62)

    # Bottom Row: Left Takeaway Card + Right Fig 3 (5-Model Alpha-Beta Minimax Phase Maps)
    add_card(s_dse3, 0.35, 3.78, 12.63, 2.68, fill_color=WHITE, border_color=BORDER_PURPLE, border_pt=1.1)
    add_tag_bar(s_dse3, 0.48, 3.86, 3.82, 0.28, "2. 5 大模型 (α, β) 预算相图规律", fill_color=PURPLE, font_size=10.2)
    add_textbox(s_dse3, 0.48, 4.20, 3.82, 2.18, [
        ("• 功耗墙主导阶梯跃迁：", "在常规面积区间 α∈[0.25,0.40] 呈干净水平色带，最优配比对 α 不敏感，随 β 放宽单调变宽。", PURPLE),
        ("• 注意力稀疏化演进阶梯：", "近期 P0–P4 中，全注意模型(Qwen3/gpt-oss) 偏 1:4:4，混合线性(Qwen4) 跃升 1:4:8，全稀疏(DeepSeek) 进至 1:6:12。", ACCENT_BLUE),
        ("• 5×5 子格积分平滑：", "消除离散核数跳变锯齿，清晰界定架构切换边界。"),
    ], default_size=9.1, line_spacing=1.16)
    add_picture_fit(s_dse3, FIG_DSE_PHASE, 4.38, 3.84, 8.48, 2.56)

    add_bottom_banner(s_dse3, "α∈[0.25,0.40] 呈干净水平色带，功耗墙 β 主导阶梯跃迁；1:4:8 跨代际均衡最优，1:2:8(≥90%) 与 1:2:12(≥80%) 领跑 FP4 专精。")

    # =========================================================================
    # SLIDE 13: 二、研究内容与进展 — 阶段性核心发现与总结 (Insights Updated!)
    # =========================================================================
    s_sum = prs.slides.add_slide(layout_title_only)
    set_slide_title(s_sum, "阶段性总结：核心技术贡献与多模型 DSE 选型洞察")
    add_section_pill(s_sum, "二、研究内容与进展")

    sum_cards = [
        (0.35, 0.98, 6.18, 2.62, "贡献一：高复用、可扩展的多精度点积微架构设计", PURPLE, LIGHT_PURPLE, [
            ("• 三层解耦高复用：", "提出 Lane-Group-DP 分层微架构，单一核芯支持 9 种主流浮点/整数/微缩放格式及多级缩放，12nm 1.2GHz 全格式能效/面效达 11.99 TFLOPS/W 与 10.76 TFLOPS/mm²，显著领先同类设计。"),
            ("• 插件式配比扩展：", "沿归约维 K 按需增配 E / QE / Q 专用低精度组并联动自适应后端，一套架构无缝生成全部 11 种非对称算力配比。"),
        ]),
        (6.80, 0.98, 6.18, 2.62, "贡献二：对标 B200 确立精度位宽与并行度边界", ACCENT_GREEN, LIGHT_GREEN, [
            ("• 完备基准验证：", "以 256-bit MPFR 为无损真值、实测 NVIDIA B200 为标尺，构建覆盖 Qwen3-8B 切片与极端压测的 308,500 笔点积验证集。"),
            ("• 精准设计边界：", "锁定 S3=27 bit / S6=36 bit 达不低于 B200 精度（INT8 逐位精确），并综合面积摊薄与 1 GHz 时序定型基础并行度 K_BF16=16。"),
        ]),
        (0.35, 3.78, 6.18, 2.62, "发现三：低精度扩容“亚线性杠杆”与 FP8/FP4 功耗分化", ACCENT_ORANGE, LIGHT_ORANGE, [
            ("• 亚线性面积与能效红利：", "11 配比 12nm 实测表明，2× FP4 (1:2:8) 仅增 32.7% 面积，面效 +50.7%、能效 +29.2%；4× FP4 (1:2:16) 面积 2.04×，面效 +95.7%、能效 +45.7%。"),
            ("• FP8 扩容功耗陡增：", "4× FP8 (1:8:4) 总功耗飙升至 3.32× (46.2 mW)，为同倍数 FP4 (28.2 mW) 的 1.64×，成为后续功耗墙暗硅截断的根本物理诱因。"),
        ]),
        (6.80, 3.78, 6.18, 2.62, "发现四：多模型 DSE 揭示暗硅截断与分层芯片选型法则", ACCENT_BLUE, LIGHT_BLUE, [
            ("• 功耗墙主导 & 均衡首选：", "真实面积区间 α∈[0.25,0.40] 内最优配比由功耗墙 β 主导；1:4:8 跨代际模型均衡抗风险最优（Qwen4 三料第一，DeepSeek R4% 仅 8% 且全场景保底 0.99×）。"),
            ("• 保底专精 & 封杀极端偏科：", "守 ≥90% 安全线选 1:2:8 (FP4 1.72×)，近期偏 FP8 选 1:4:4 (R4%=14%)，≥80% 专精选 1:2:12 (1.83×)；FP8 辅助算子封杀纯偏 FP4。"),
        ]),
    ]
    for sx, sy, sw, sh, stitle, scol, sbg, slines in sum_cards:
        add_card(s_sum, sx, sy, sw, sh, fill_color=sbg, border_color=scol, radius=0.06, border_pt=1.2)
        add_tag_bar(s_sum, sx + 0.14, sy + 0.12, sw - 0.28, 0.36, stitle, fill_color=scol, text_color=WHITE, font_size=11.4)
        add_textbox(s_sum, sx + 0.16, sy + 0.54, sw - 0.32, sh - 0.62, slines, default_size=10.2, line_spacing=1.18)

    add_bottom_banner(s_sum, "已完整打通“量化需求 → 高复用微架构 → 精度边界 → 11 配比实测 PPA → 5 模型双约束 DSE 选型法则”全链路闭环。")

    # =========================================================================
    # SLIDE 14: 三、下一步工作计划 — 片上存储/带宽耦合深化与毕业论文撰写
    # =========================================================================
    s10 = prs.slides.add_slide(layout_title_only)
    set_slide_title(s10, "下一步工作计划：系统存储/带宽耦合深化与毕业论文撰写")
    add_section_pill(s10, "三、下一步工作计划")

    tasks = [
        ("核心工作一：深化片上存储 / HBM 访存带宽耦合与扩展路径对照", ACCENT_BLUE, LIGHT_BLUE,
         "• 系统级约束补齐：在现有多模型 Prefill 双约束 DSE 框架基础上，进一步引入片上 SRAM 宽端口面积与搬移能耗税、算子分块利用率及 Decode 阶段片外 HBM 访存带宽约束；\n• 扩展路径权衡：完善同配比下归约维 K 扩展与空间列 N 扩展的系统级供数带宽与能效对照，使算力配比选型准则更加贴近真实芯片端到端执行。"),
        ("核心工作二：毕业论文全稿撰写、全链路图表规范化与答辩准备", ACCENT_GREEN, LIGHT_GREEN,
         "• 论文撰写与整合：系统梳理“多格式量化实证 → 高复用多精度 DP 微架构与精度验证 → 11 种非对称配比 PPA 剖析 → 多模型软硬件联合 DSE 选型”四章主体内容；\n• 修改与答辩：完成全链路实验数据核验与论文图表规范化，推进校企导师多轮审阅修改、盲审送审及最终毕业答辩。"),
    ]
    yt = 1.02
    for title, col, bg, body in tasks:
        ht = 2.52 if "一" in title else 2.48
        add_card(s10, 0.35, yt, 7.25, ht, fill_color=bg, border_color=col, radius=0.06, border_pt=1.2)
        add_textbox(s10, 0.50, yt + 0.10, 6.95, 0.34, [(title, "", col, 12.6)])
        add_textbox(s10, 0.50, yt + 0.48, 6.95, ht - 0.56, [body], default_size=11.2, line_spacing=1.22)
        yt += ht + 0.22

    add_card(s10, 7.82, 1.02, 5.16, 2.25, fill_color=WHITE, border_color=BORDER_PURPLE, border_pt=1.2)
    add_tag_bar(s10, 7.97, 1.14, 4.86, 0.34, "端到端芯片级协同评估深化路线", fill_color=DARK_PURPLE, font_size=11.4)
    add_card(s10, 8.00, 1.62, 1.46, 1.46, fill_color=LIGHT_PURPLE, border_color=PURPLE, radius=0.08)
    add_textbox(s10, 8.04, 1.72, 1.38, 1.28, [("已完成底座\n", "", PURPLE, 10.6), ("11 配比实测 PPA\n5 模型双约束 DSE\n暗硅与帕累托前沿", "", TEXT_DARK, 9.4)], align=PP_ALIGN.CENTER, line_spacing=1.18)
    add_textbox(s10, 9.48, 2.12, 0.28, 0.40, [("+", "", PURPLE, 16)], align=PP_ALIGN.CENTER)
    add_card(s10, 9.78, 1.62, 1.46, 1.46, fill_color=LIGHT_BLUE, border_color=ACCENT_BLUE, radius=0.08)
    add_textbox(s10, 9.82, 1.72, 1.38, 1.28, [("下一步补齐\n", "", ACCENT_BLUE, 10.6), ("片上 SRAM 端口税\nDecode HBM 带宽\nK/N 扩展系统对照", "", TEXT_DARK, 9.4)], align=PP_ALIGN.CENTER, line_spacing=1.18)
    add_textbox(s10, 11.26, 2.12, 0.26, 0.40, [("→", "", ACCENT_ORANGE, 16)], align=PP_ALIGN.CENTER)
    add_card(s10, 11.54, 1.62, 1.30, 1.46, fill_color=LIGHT_ORANGE, border_color=ACCENT_ORANGE, radius=0.08)
    add_textbox(s10, 11.57, 1.72, 1.24, 1.28, [("论文定稿\n", "", ACCENT_ORANGE, 10.6), ("完备选型准则\n全链路图表\n高质量毕业答辩", "", TEXT_DARK, 9.4)], align=PP_ALIGN.CENTER, line_spacing=1.18)

    ts = s10.shapes.add_table(4, 2, Inches(7.82), Inches(3.48), Inches(5.16), Inches(2.76))
    style_table(
        ts.table, [1.32, 3.84],
        ["阶段规划", "核心任务与可检查里程碑"],
        [
            ["阶段 A\n(存储/带宽)", "在现有多模型 DSE 中耦合片上 SRAM 端口开销、HBM 带宽与 K/N 扩展系统对照实验"],
            ["阶段 B\n(论文初稿)", "整合微架构、精度边界、11 配比 PPA 与多模型 DSE 选型结论，完成硕士学位论文初稿"],
            ["阶段 C\n(定稿答辩)", "全链路图表与数据核验、校企导师多轮审阅修改、盲审送审与最终毕业答辩"],
        ],
        font_size=10.6, highlight_rows={0}
    )

    add_bottom_banner(s10, "课题主体研究已完成约 85%，后续聚焦系统存储/带宽纵深验证与学位论文高质量撰稿，按期交付风险可控。")

    # =========================================================================
    # SLIDE 14: 四、附录 — 阶段性研究成果与主要参考文献
    # =========================================================================
    s11 = prs.slides.add_slide(layout_title_only)
    set_slide_title(s11, "附录：阶段性研究成果与主要参考文献")
    add_section_pill(s11, "四、附录")

    # Top: Research Achievements (synced with user's actual patent & papers)
    add_card(s11, 0.35, 0.94, 12.63, 2.74, fill_color=LIGHT_PURPLE, border_color=BORDER_PURPLE, radius=0.06, border_pt=1.1)
    add_tag_bar(s11, 0.50, 1.04, 2.40, 0.32, "研究成果（专利与论文）", fill_color=PURPLE, font_size=11.2)
    add_textbox(s11, 0.52, 1.40, 12.30, 2.22, [
        ("发明专利：", "", DARK_PURPLE, 10.6),
        ("[1] ", "宋晓有, 刘威, 马鸣远, 何虎. 一种张量计算协处理器. 申请号: 202511404187.6（进入实质审查）.", TEXT_DARK, 10.0),
        ("发表论文：", "", DARK_PURPLE, 10.6),
        ("[1] ", "X. Song, W. Liu, W. He, X. Yuan, et al., \"DP-Puzzle: Exploring Throughput Ratios in Multi-Precision Tensor Cores with Composable Dot-Product Units,\" Design Automation Conference (DAC), 2027 (Under Review).", TEXT_DARK, 9.8),
        ("[2] ", "W. Liu, Y. Yu, Q. Liu, X. Song, et al., \"TensorGauge: A Pre-Silicon End-to-End Framework for Quantifying Numerical Effects of Tensor Core Microarchitecture in GEMM,\" Proc. 33rd IEEE ARITH, 2026, pp. 145–152.", TEXT_DARK, 9.8),
        ("[3] ", "W. Liu, M. Ma, Y. Yu, X. Song, et al., \"TensorForge: Synthesis-Backed Design Space Exploration of Multi-Precision Tensor Core Microarchitectures,\" Proc. IEEE/ACM ICCAD, 2026.", TEXT_DARK, 9.8),
    ], default_size=9.8, default_color=TEXT_DARK, line_spacing=1.14)

    # Bottom: Main References (cross-referenced [1]-[8] across Slides 3, 4, 5, 7)
    add_card(s11, 0.35, 3.80, 12.63, 3.24, fill_color=BG_LIGHT, border_color=BORDER_GRAY, radius=0.06)
    add_tag_bar(s11, 0.50, 3.90, 2.40, 0.32, "主要参考文献", fill_color=DARK_PURPLE, font_size=11.2)
    add_textbox(s11, 0.52, 4.26, 12.30, 2.72, [
        ("[1] ", "Qwen Team, \"Qwen3 Technical Report,\" arXiv:2505.09388, 2025; Y. Chen et al., \"RaZeR: Pushing the Limits of NVFP4 Quantization with Redundant Zero Remapping,\" arXiv:2501.04052, 2025."),
        ("[2] ", "OCP Microscaling Formats (MX) Specification v1.0, 2023; B. D. Rouhani et al., \"With Shared Microexponents, A Little Shifting Goes a Long Way,\" ISCA 2023."),
        ("[3] ", "P. Xie et al., \"Bit-Accurate Modeling of GPU Matrix Multiply-Accumulate Units (MMA-Sim),\" arXiv:2511.10909, 2025."),
        ("[4] ", "NVIDIA Blackwell / B300 / Rubin, AMD CDNA4 (MI355X/MI455X), AWS Trainium2/Trainium3 & Huawei Ascend 950PR/960PR Architecture Specifications."),
        ("[5] ", "Huawei HiFloat4 (HiF4) Hierarchical Microscaling Format Technical Report."),
        ("[6] ", "N. Rout and B. Tine, \"Ten-Four: An Open-Source Fused Dot Product Unit for Mixed-Precision GPGPU Tensor Cores,\" arXiv:2512.00053v3, 2026."),
        ("[7] ", "J. Wang et al., \"TransDot: An Area-efficient Reconfigurable Floating-Point Unit for Trans-Precision Dot-Product Accumulation,\" Proc. IEEE FCCM, pp. 171–175, 2026."),
        ("[8] ", "L. Bertaccini et al., \"MiniFloats on RISC-V Cores: ISA Extensions With Mixed-Precision Short Dot Products,\" IEEE Trans. Emerg. Topics Comput., vol. 12, no. 4, pp. 1040–1055, 2024."),
    ], default_size=9.5, default_color=TEXT_DARK, line_spacing=1.12)

    # =========================================================================
    # SLIDE 12: 致谢 (使用原模板封面/尾页板式)
    # =========================================================================
    s12 = prs.slides.add_slide(layout_cover)
    for sh in s12.placeholders:
        if sh.placeholder_format.idx == 0:
            sh.text = "敬请各位老师批评指正！"
        elif sh.placeholder_format.idx == 1:
            sh.text = "宋晓有\n清华大学集成电路学院   华为技术有限公司\n2026年12月17日"

    prs.save(OUT_PATH)
    print(f"SUCCESS: Saved {len(prs.slides)} slides to {OUT_PATH}")


if __name__ == "__main__":
    build_deck()
