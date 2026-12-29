# ============================================================
#  THE ARCHITECT BOT — utils/cards.py
#  Luxury Level-Up Card Generator using Pillow (PIL)
#  Custom aesthetic designed exclusively for The Richmen's Estate
# ============================================================

import asyncio
import io
import os
import logging
from PIL import Image, ImageDraw, ImageFont, ImageOps
import discord

log = logging.getLogger("architect.cards")

# Colour Palette — Luxury Obsidian & Estate Gold
BG_START     = (15, 16, 21, 255)
BG_END       = (25, 27, 36, 255)
ESTATE_GOLD  = (201, 168, 76, 255)
LIGHT_GOLD   = (245, 215, 120, 255)
MUTED_GOLD   = (201, 168, 76, 150)
TEXT_WHITE   = (235, 240, 250, 255)
TEXT_MUTED   = (145, 150, 165, 255)
PILL_BG      = (26, 28, 38, 255)


def _get_font(size: int, bold: bool = True):
    candidates = [
        "C:/Windows/Fonts/segoeuib.ttf" if bold else "C:/Windows/Fonts/segoeui.ttf",
        "C:/Windows/Fonts/arialbd.ttf" if bold else "C:/Windows/Fonts/arial.ttf",
        "C:/Windows/Fonts/calibrib.ttf" if bold else "C:/Windows/Fonts/calibri.ttf",
    ]
    for p in candidates:
        if os.path.exists(p):
            try:
                return ImageFont.truetype(p, size)
            except Exception:
                continue
    return ImageFont.load_default()


def create_level_up_image(
    username: str,
    old_level: int,
    new_level: int,
    role_name: str | None = None,
    avatar_bytes: bytes | None = None,
) -> io.BytesIO:
    """
    Renders a high-resolution, luxury level-up image card (760x240 px).
    Returns an in-memory PNG BytesIO object.
    """
    W, H = 760, 240
    base = Image.new("RGBA", (W, H), BG_START)
    draw = ImageDraw.Draw(base)

    # 1. Subtle horizontal gradient background
    for x in range(W):
        ratio = x / W
        r = int(BG_START[0] + ratio * (BG_END[0] - BG_START[0]))
        g = int(BG_START[1] + ratio * (BG_END[1] - BG_START[1]))
        b = int(BG_START[2] + ratio * (BG_END[2] - BG_START[2]))
        draw.line([(x, 0), (x, H)], fill=(r, g, b, 255))

    # 2. Outer luxury rounded border & left gold accent
    draw.rounded_rectangle([(0, 0), (W - 1, H - 1)], radius=18, outline=(201, 168, 76, 110), width=2)
    draw.rounded_rectangle([(0, 0), (10, H - 1)], radius=5, fill=ESTATE_GOLD)

    # 3. Avatar box
    av_size = 150
    av_x, av_y = 40, 45

    av_img = None
    if avatar_bytes:
        try:
            av_img = Image.open(io.BytesIO(avatar_bytes)).convert("RGBA")
            av_img = av_img.resize((av_size, av_size), Image.Resampling.LANCZOS)
        except Exception as e:
            log.debug(f"Failed to decode avatar bytes: {e}")
            av_img = None

    if not av_img:
        av_img = Image.new("RGBA", (av_size, av_size), (32, 35, 48, 255))
        av_draw = ImageDraw.Draw(av_img)
        av_draw.ellipse([(12, 12), (av_size - 12, av_size - 12)], fill=(201, 168, 76, 40))
        mono_font = _get_font(64, bold=True)
        initial = (username[:1] or "M").upper()
        av_draw.text((av_size // 2, av_size // 2 - 4), initial, font=mono_font, fill=LIGHT_GOLD, anchor="mm")

    # Crop avatar to smooth circle
    mask = Image.new("L", (av_size, av_size), 0)
    mask_draw = ImageDraw.Draw(mask)
    mask_draw.ellipse([(0, 0), (av_size, av_size)], fill=255)

    output = ImageOps.fit(av_img, mask.size, centering=(0.5, 0.5))
    output.putalpha(mask)
    base.paste(output, (av_x, av_y), output)

    # Luxury double halo rings around avatar
    draw.ellipse([(av_x - 3, av_y - 3), (av_x + av_size + 3, av_y + av_size + 3)], outline=ESTATE_GOLD, width=3)
    draw.ellipse([(av_x - 7, av_y - 7), (av_x + av_size + 7, av_y + av_size + 7)], outline=(201, 168, 76, 60), width=1)

    # 4. Fonts
    font_brand = _get_font(12, bold=True)
    font_user = _get_font(21, bold=True)
    font_title = _get_font(38, bold=True)
    font_levels = _get_font(25, bold=True)
    font_role = _get_font(15, bold=True)
    font_motto = _get_font(13, bold=False)

    # 5. Estate Watermark Top Right
    brand_text = "THE RICHMEN'S ESTATE"
    draw.text((W - 32, 24), brand_text, font=font_brand, fill=MUTED_GOLD, anchor="ra")

    text_x = av_x + av_size + 32

    # 6. Member Display Name
    clean_user = username.strip()[:22].upper()
    draw.text((text_x, 34), clean_user, font=font_user, fill=TEXT_WHITE)

    # 7. "LEVEL UP!" with subtle drop shadow
    draw.text((text_x + 2, 63 + 2), "LEVEL UP!", font=font_title, fill=(0, 0, 0, 180))
    draw.text((text_x, 63), "LEVEL UP!", font=font_title, fill=LIGHT_GOLD)

    # 8. Level Progression Pill Box
    pill_x = text_x
    pill_y = 120
    pill_w = 210
    pill_h = 46
    draw.rounded_rectangle(
        [(pill_x, pill_y), (pill_x + pill_w, pill_y + pill_h)],
        radius=10,
        fill=PILL_BG,
        outline=(201, 168, 76, 140),
        width=1,
    )

    center_y = pill_y + pill_h // 2
    old_str = str(old_level)
    new_str = str(new_level)

    old_bbox = font_levels.getbbox(old_str)
    new_bbox = font_levels.getbbox(new_str)
    old_w = old_bbox[2] - old_bbox[0]
    new_w = new_bbox[2] - new_bbox[0]

    arrow_w = 26
    spacing = 16
    total_prog_w = old_w + spacing + arrow_w + spacing + new_w
    start_prog_x = pill_x + (pill_w - total_prog_w) // 2

    # Draw old level
    draw.text((start_prog_x, center_y - 1), old_str, font=font_levels, fill=(200, 205, 215, 255), anchor="lm")

    # Draw crisp vector right arrow
    arrow_x1 = start_prog_x + old_w + spacing
    arrow_x2 = arrow_x1 + arrow_w - 6
    draw.line([(arrow_x1, center_y), (arrow_x2, center_y)], fill=ESTATE_GOLD, width=3)
    draw.polygon(
        [
            (arrow_x2 + 6, center_y),
            (arrow_x2 - 2, center_y - 6),
            (arrow_x2 - 2, center_y + 6),
        ],
        fill=ESTATE_GOLD,
    )

    # Draw new level
    draw.text((arrow_x1 + arrow_w + spacing, center_y - 1), new_str, font=font_levels, fill=LIGHT_GOLD, anchor="lm")

    # 9. Rank Title Tag
    if role_name:
        role_label = f"RANK: {role_name.upper()}"
        r_bbox = font_role.getbbox(role_label)
        rw = (r_bbox[2] - r_bbox[0]) + 26
        rx = pill_x + pill_w + 14
        draw.rounded_rectangle(
            [(rx, pill_y + 3), (rx + rw, pill_y + pill_h - 3)],
            radius=8,
            fill=(201, 168, 76, 35),
            outline=(201, 168, 76, 180),
            width=1,
        )
        draw.text((rx + 13, center_y - 1), role_label, font=font_role, fill=LIGHT_GOLD, anchor="lm")

    # 10. Empire Subtitle Motto
    draw.text(
        (text_x, 185),
        "From Stranger to King — The empire honors your dedication.",
        font=font_motto,
        fill=TEXT_MUTED,
    )

    buf = io.BytesIO()
    base.save(buf, format="PNG", optimize=True)
    buf.seek(0)
    return buf


async def generate_level_up_card(
    member: discord.Member,
    old_level: int,
    new_level: int,
    role_name: str | None = None,
) -> io.BytesIO:
    """Async wrapper that fetches the member's avatar and renders the luxury level-up card."""
    avatar_bytes = None
    if member.display_avatar:
        try:
            avatar_bytes = await member.display_avatar.read()
        except Exception as e:
            log.debug(f"Failed to fetch avatar for {member}: {e}")
            avatar_bytes = None

    return await asyncio.to_thread(  # drawing takes a moment and must not block the bot
        create_level_up_image,
        username=member.display_name,
        old_level=old_level,
        new_level=new_level,
        role_name=role_name,
        avatar_bytes=avatar_bytes,
    )
