"""The app's look: colours and shapes from the README banner (night blue, warm orange, sound bars). Layout rules are in
assets/app.css. The same dark look is used whatever the Windows theme is, because the page is mostly video."""
from html import escape

import gradio as gr

from .settings import FONTS_DIR, ROOT

CSS_FILE = ROOT / "assets" / "app.css"
BARS = [9, 16, 7, 20, 13, 24, 11, 18, 8, 22, 15, 10]      # heights in px, like the banner's sound bars


def _theme():
    night, panel, raised, line = "#0b1020", "#131a30", "#1c2542", "#2c3658"
    text, muted, orange, butter, ink = "#eef1fa", "#a9b2ce", "#fb923c", "#fde68a", "#1b1006"
    look = dict(
        body_background_fill=night, body_text_color=text, body_text_color_subdued=muted,
        background_fill_primary=panel, background_fill_secondary=raised,
        border_color_primary=line, border_color_accent=orange, color_accent=orange, color_accent_soft="#33261f",
        link_text_color=butter, link_text_color_hover=orange, link_text_color_visited=butter, link_text_color_active=orange,
        code_background_fill=raised,
        block_background_fill="transparent", block_border_width="0px", block_shadow="none",
        block_label_background_fill="transparent", block_label_text_color=muted, block_label_border_width="0px",
        block_title_text_color=text, block_title_text_weight="600", block_info_text_color=muted,
        input_background_fill=panel, input_background_fill_focus=panel, input_border_color=line,
        input_border_color_focus=orange, input_placeholder_color="#8d97b8", input_shadow="none",
        input_shadow_focus="none",
        checkbox_background_color=panel, checkbox_background_color_selected=orange, checkbox_border_color="#5b6690",
        checkbox_border_color_selected=orange, checkbox_label_background_fill=panel,
        checkbox_label_background_fill_hover=raised, checkbox_label_background_fill_selected=raised,
        checkbox_label_border_color=line, checkbox_label_border_color_selected=orange, checkbox_label_text_color=text,
        checkbox_label_text_color_selected=text, checkbox_label_shadow="none",
        slider_color=orange, loader_color=orange, stat_background_fill=orange,
        table_border_color=line, table_even_background_fill=panel, table_odd_background_fill=panel,
        table_row_focus=raised, table_text_color=text,
        button_primary_background_fill=orange, button_primary_background_fill_hover="#fdba74",
        button_primary_text_color=ink, button_primary_text_color_hover=ink, button_primary_border_color=orange,
        button_secondary_background_fill=raised, button_secondary_background_fill_hover=line,
        button_secondary_text_color=text, button_secondary_border_color=line)
    base = gr.themes.Base(primary_hue="orange", secondary_hue="orange", neutral_hue="slate", radius_size="lg")
    known = set(gr.themes.Base.set.__code__.co_varnames)
    return base.set(**look, **{f"{k}_dark": v for k, v in look.items() if f"{k}_dark" in known},
                    button_large_radius="12px", button_small_radius="10px", input_radius="12px", block_radius="14px",
                    input_border_width="1px", checkbox_label_border_width="1px")


THEME = _theme()
# The caption fonts, so Indian-language text looks the same in the page as in the video.
FONTS_CSS = "".join(
    f"@font-face{{font-family:'LC Indic';src:url('/gradio_api/file={(FONTS_DIR / name).as_posix()}');"
    f"unicode-range:{chars};font-display:swap}}"
    for name, chars in (("NotoSansMalayalam.ttf", "U+0D00-0D7F"), ("NotoSansDevanagari.ttf", "U+0900-097F"),
                        ("NotoSansTamil.ttf", "U+0B80-0BFF")))


def _bars(heights, filled):
    return "".join(f'<i class="{"on" if k < filled else ""}" style="height:{h}px"></i>' for k, h in enumerate(heights))


HEADER = (f'<header class="lc-head"><span class="lc-bars" aria-hidden="true">{_bars((12, 24, 16, 28, 10), 5)}</span>'
          '<div><h1>LiveCrumbs</h1><p>Finished live streams in, captioned clips out</p></div></header>')


def progress(title, stage, fraction, message):
    """The running job: sound bars that fill up."""
    pct = int(fraction * 100)
    return (f'<div class="lc-now"><strong>{escape(title)}</strong>'
            f'<div class="lc-bars" role="progressbar" aria-valuenow="{pct}" aria-valuemin="0" aria-valuemax="100" '
            f'aria-label="{escape(stage)}">{_bars(BARS * 3, round(fraction * 36))}</div>'
            f'<p>{escape(stage)}, {pct}%<br><small>{escape(message)}</small></p></div>')
