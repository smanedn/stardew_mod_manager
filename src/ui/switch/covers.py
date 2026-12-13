"""Procedural Nintendo Switch-style tile cover artwork generator for modpacks."""

from __future__ import annotations

import hashlib
import re
from pathlib import Path

from PIL import Image, ImageDraw, ImageFont, ImageOps

_COVER_PALETTES: tuple[tuple[str, str], ...] = (
    ("#00A8E8", "#006494"),  # Joy-Con Neon Blue
    ("#FF4554", "#B91C1C"),  # Joy-Con Neon Red
    ("#16A34A", "#0F766E"),  # Junimo Emerald
    ("#8B5CF6", "#4338CA"),  # Stardrop Violet
    ("#F59E0B", "#C2410C"),  # Autumn Harvest
    ("#06B6D4", "#1D4ED8"),  # Ginger Ocean
    ("#EC4899", "#9D174D"),  # Fairy Rose
    ("#65A30D", "#15803D"),  # Meadow Green
)

_CUSTOM_COVER_FILES = ("cover.png", "cover.jpg", "banner.png", "banner.jpg", "icon.png")


def _hex_to_rgb(hex_color: str) -> tuple[int, int, int]:
    clean = hex_color.lstrip("#")
    return (int(clean[0:2], 16), int(clean[2:4], 16), int(clean[4:6], 16))


def _round_corners(image: Image.Image, radius: int) -> Image.Image:
    rgba = image.convert("RGBA")
    mask = Image.new("L", rgba.size, 0)
    draw = ImageDraw.Draw(mask)
    draw.rounded_rectangle([(0, 0), (rgba.width - 1, rgba.height - 1)], radius=radius, fill=255)
    result = Image.new("RGBA", rgba.size, (0, 0, 0, 0))
    result.paste(rgba, (0, 0), mask)
    return result


def _initials(name: str) -> str:
    words = [w for w in re.split(r"[\s_\-]+", name.strip()) if w and w[0].isalnum()]
    if not words:
        return "MP"
    if len(words) == 1:
        return words[0][:2].upper()
    return f"{words[0][0]}{words[1][0]}".upper()


def _load_font(size: int) -> ImageFont.FreeTypeFont | ImageFont.ImageFont:
    for font_name in ("segoeuib.ttf", "segoeui.ttf", "arialbd.ttf", "arial.ttf"):
        try:
            return ImageFont.truetype(font_name, size)
        except OSError:
            continue
    return ImageFont.load_default()


def _make_gradient(size: tuple[int, int], top_hex: str, bottom_hex: str) -> Image.Image:
    width, height = size
    r1, g1, b1 = _hex_to_rgb(top_hex)
    r2, g2, b2 = _hex_to_rgb(bottom_hex)
    img = Image.new("RGBA", (width, height))
    draw = ImageDraw.Draw(img)
    denom = max(1, height - 1)
    for y in range(height):
        t = y / denom
        r = round(r1 + (r2 - r1) * t)
        g = round(g1 + (g2 - g1) * t)
        b = round(b1 + (b2 - b1) * t)
        draw.line([(0, y), (width, y)], fill=(r, g, b, 255))
    return img


def _find_mod_preview_images(
    modpack_dir: Path | None, icon_cache_dir: Path | None, limit: int = 4
) -> list[Path]:
    """Quickly find up to `limit` local/cached mod images inside a modpack folder."""
    if modpack_dir is None or not modpack_dir.is_dir():
        return []
    found: list[Path] = []
    try:
        entries = sorted(modpack_dir.iterdir(), key=lambda p: p.name.lower())
    except OSError:
        return []

    for entry in entries:
        if len(found) >= limit:
            break
        if not entry.is_dir() or entry.name.startswith("."):
            continue
        for rel in ("icon.png", "preview.png", "logo.png", "assets/icon.png"):
            cand = entry / rel
            if cand.is_file():
                found.append(cand)
                break
        else:
            if icon_cache_dir and icon_cache_dir.is_dir():
                cached = icon_cache_dir / f"{entry.name}.png"
                if cached.is_file():
                    found.append(cached)
    return found


def generate_modpack_cover(
    profile_id: str,
    display_name: str,
    modpack_dir: Path | None = None,
    icon_cache_dir: Path | None = None,
    size: tuple[int, int] = (176, 132),
) -> Image.Image:
    """Generate a crisp Switch-style cover image (custom art, 2x2 mosaic, or gradient emblem)."""
    width, height = size
    radius = 12

    # 1. Custom cover image placed directly in SVMM_Data/modpacks/<Profile>/
    if modpack_dir is not None and modpack_dir.is_dir():
        for name in _CUSTOM_COVER_FILES:
            custom = modpack_dir / name
            if custom.is_file():
                try:
                    with Image.open(custom) as raw:
                        fitted = ImageOps.fit(
                            raw.convert("RGBA"), size, method=Image.Resampling.LANCZOS
                        )
                    return _round_corners(fitted, radius)
                except OSError:
                    pass

    digest = hashlib.sha256(profile_id.encode("utf-8", errors="ignore")).digest()
    top_hex, bottom_hex = _COVER_PALETTES[digest[0] % len(_COVER_PALETTES)]
    canvas = _make_gradient(size, top_hex, bottom_hex)

    # 2. If modpack has 2+ local/cached mod previews, render a clean 2x2 art collage
    previews = _find_mod_preview_images(modpack_dir, icon_cache_dir, limit=4)
    if len(previews) >= 2:
        pad = 10
        gap = 6
        cell_w = (width - pad * 2 - gap) // 2
        cell_h = (height - pad * 2 - gap) // 2
        positions = [
            (pad, pad),
            (pad + cell_w + gap, pad),
            (pad, pad + cell_h + gap),
            (pad + cell_w + gap, pad + cell_h + gap),
        ]
        for idx, img_path in enumerate(previews[:4]):
            try:
                with Image.open(img_path) as raw:
                    tile = ImageOps.fit(
                        raw.convert("RGBA"), (cell_w, cell_h), method=Image.Resampling.LANCZOS
                    )
                tile = _round_corners(tile, 8)
                canvas.alpha_composite(tile, dest=positions[idx])
            except OSError:
                continue
        return _round_corners(canvas, radius)

    # 3. Stylized Nintendo Switch cartridge gradient cover with geometric sheen & emblem
    overlay = Image.new("RGBA", size, (0, 0, 0, 0))
    draw = ImageDraw.Draw(overlay)
    draw.ellipse(
        [(-width // 3, -height // 2), (width * 2 // 3, height // 2)],
        fill=(255, 255, 255, 28),
    )
    draw.ellipse(
        [(width // 2, height // 3), (width + width // 3, height + height // 2)],
        fill=(0, 0, 0, 32),
    )
    # Subtle inner border highlight
    draw.rounded_rectangle(
        [(2, 2), (width - 3, height - 3)],
        radius=radius - 2,
        outline=(255, 255, 255, 55),
        width=2,
    )
    canvas = Image.alpha_composite(canvas, overlay)

    text_draw = ImageDraw.Draw(canvas)
    letters = _initials(display_name or profile_id)
    font = _load_font(round(height * 0.36))
    bbox = text_draw.textbbox((0, 0), letters, font=font)
    tw = bbox[2] - bbox[0]
    th = bbox[3] - bbox[1]
    tx = (width - tw) / 2 - bbox[0]
    ty = (height - th) / 2 - bbox[1] - 4
    text_draw.text((tx + 2, ty + 2), letters, fill=(0, 0, 0, 75), font=font)
    text_draw.text((tx, ty), letters, fill=(255, 255, 255, 245), font=font)

    return _round_corners(canvas, radius)
