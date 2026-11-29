"""
AI Music Studio - Artwork Generation.
Generates cover art and thumbnails using Cloudflare Workers AI (text-to-image)
with a free, local Pillow fallback. Artwork is always thematically matched to
the music (genre, mood, instruments, environment).

No paid APIs. OAuth/token credentials live only in GitHub Secrets or env vars,
never in source code. If credentials are missing or the API fails, the system
automatically falls back to procedurally generated artwork.
"""

import os
import io
import json
import logging
import subprocess
from typing import Optional, Dict, Any, Tuple
from PIL import Image, ImageDraw, ImageFont

from synth_engine import SR

try:
    from cloudflare_ai import CloudflareAIClient, CloudflareAIError
    HAS_CLOUDFLARE = True
except ImportError:
    HAS_CLOUDFLARE = False

logger = logging.getLogger(__name__)
PROMPT_TEMPLATES = {
    "rainy_cafe": "Cinematic cozy cafe interior, rain running down window glass, warm amber lighting, steaming coffee cup, soft bokeh, atmospheric depth, peaceful mood, 8k, cinematic lighting, landscape orientation, no text",
    "forest_morning": "Peaceful forest at sunrise, mist between tall pine trees, golden sunlight filtering through leaves, natural atmospheric depth, soft colors, cinematic landscape, no text",
    "ocean_dreams": "Calm ocean shoreline, soft moonlight reflected on gentle waves, distant clouds, peaceful atmosphere, cinematic landscape, natural colors, no text",
    "deep_sleep": "Deep sleep night landscape, distant mountains, starry sky, soft moonlight, atmospheric mist, deep blue tones, tranquil cinematic composition, no text",
    "mountain_stream": "Mountain stream flowing over rocks, pine forest, fresh mountain air, sunlight through trees, crisp natural landscape, cinematic lighting, no text",
    "desert_night": "Desert dunes at night, starry sky, crescent moon, warm sand, atmospheric perspective, meditative empty landscape, cinematic night, no text",
    "winter_cabin": "Cozy log cabin in snowy forest, warm light glowing from windows, gentle snowfall, winter wonderland, cinematic winter scene, no text",
    "night_forest": "Dark forest at night, subtle moonlight filtering through trees, mist, mysterious atmosphere, deep forest woods, cinematic fantasy landscape, no text",
    "lofi_study": "Cozy study desk beside rainy window, warm desk lamp, open notebook, books, atmospheric nighttime lighting, cinematic composition, study ambience, no text",
    "jazzy_background": "Jazz lounge interior, night city through window, warm lighting, piano, amber glow, elegant sophisticated atmosphere, cinematic, no text",
}

SUBTITLE_PREFIX = {
    "deep_focus": "Deep Focus",
    "lofi_instrumental": "Lo-fi Instrumental",
    "piano_ambient": "Piano Ambient",
    "concentration": "Concentration Soundscape",
    "deep_sleep": "Deep Sleep Ambient",
    "soft_piano": "Soft Sleep Piano",
    "rain_atmosphere": "Rain Atmosphere",
    "ocean_nature": "Ocean Nature Soundscape",
    "relaxing_electronic": "Relaxing Electronic",
    "lofi_chill": "Lo-fi Chill",
    "dreamy_ambient": "Dreamy Ambient",
    "jazzy_background": "Jazzy Background",
}

def make_prompt(style: str, title: str, seed: int) -> str:
    base = PROMPT_TEMPLATES.get(style, "Ambient music soundscape, atmospheric, cinematic, no text")
    return f"{base}. Seed variation {seed}."

_PALETTES = {
    "rainy_cafe": ((22, 18, 28), (58, 42, 48)),
    "forest_morning": ((18, 42, 34), (62, 112, 82)),
    "ocean_dreams": ((12, 26, 48), (38, 86, 122)),
    "deep_sleep": ((8, 12, 28), (24, 34, 68)),
    "mountain_stream": ((20, 44, 52), (58, 108, 102)),
    "desert_night": ((16, 14, 32), (62, 42, 72)),
    "winter_cabin": ((18, 26, 44), (58, 72, 98)),
    "night_forest": ((10, 18, 28), (24, 46, 56)),
    "lofi_study": ((22, 26, 42), (48, 62, 92)),
    "jazzy_background": ((14, 16, 30), (42, 34, 64)),
    "deep_focus": ((12, 24, 42), (45, 83, 105)),
    "piano_ambient": ((20, 30, 60), (60, 90, 140)),
    "concentration": ((20, 30, 50), (40, 70, 110)),
    "relaxing_electronic": ((10, 20, 40), (60, 100, 150)),
    "dreamy_ambient": ((30, 20, 50), (80, 70, 130)),
}

def _font(size: int, bold: bool = False) -> ImageFont.ImageFont:
    paths = [
        "/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf" if bold else "/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf",
        "/usr/share/fonts/truetype/liberation/LiberationSans-Bold.ttf" if bold else "/usr/share/fonts/truetype/liberation/LiberationSans-Regular.ttf",
    ]
    for p in paths:
        if os.path.exists(p):
            try:
                return ImageFont.truetype(p, size)
            except OSError:
                continue
    return ImageFont.load_default()

def _gradient(size, c1, c2):
    w, h = size
    im = Image.new("RGB", (w, h))
    px = im.load()
    for y in range(h):
        q = y / h
        row = tuple(int(c1[k] * (1 - q) + c2[k] * q) for k in range(3))
        for x in range(w):
            px[x, y] = row
    return im

def make_procedural_cover(path: str, style: str, title: str) -> bool:
    try:
        im = Image.new("RGB", (1024, 1024))
        pal = _PALETTES.get(style, ((20, 30, 60), (60, 90, 140)))
        im = _gradient((1024, 1024), pal[0], pal[1])
        d = ImageDraw.Draw(im, "RGBA")
        d.ellipse((200, 200, 824, 824), fill=(255, 255, 255, 12),
                  outline=(255, 255, 255, 80), width=4)
        f = _font(64, bold=True)
        bbox = d.textbbox((0, 0), "QUIET FREQUENCIES", font=f)
        tw = bbox[2] - bbox[0]
        d.text(((1024 - tw) / 2, 420), "QUIET FREQUENCIES", font=f,
               fill=(255, 255, 255, 220))
        f2 = _font(40)
        bbox = d.textbbox((0, 0), title, font=f2)
        tw = bbox[2] - bbox[0]
        d.text(((1024 - tw) / 2, 560), title, font=f2, fill=(255, 255, 255, 240))
        os.makedirs(os.path.dirname(path) or ".", exist_ok=True)
        im.save(path, quality=95)
        return True
    except Exception as e:
        logger.error(f"Procedural cover generation failed: {e}")
        return False

def make_procedural_thumbnail(path: str, style: str, title: str) -> bool:
    try:
        im = Image.new("RGB", (1280, 720))
        pal = _PALETTES.get(style, ((20, 30, 60), (60, 90, 140)))
        im = _gradient((1280, 720), pal[0], pal[1])
        d = ImageDraw.Draw(im, "RGBA")
        d.rounded_rectangle([60, 560, 1220, 690], radius=30, fill=(0, 0, 0, 100))
        f = _font(64, bold=True)
        bbox = d.textbbox((0, 0), title, font=f)
        tw = bbox[2] - bbox[0]
        d.text(((1280 - tw) / 2, 575), title, font=f, fill=(255, 255, 255, 240))
        f2 = _font(32)
        d.text((100, 20), "QUIET FREQUENCIES", font=f2,
               fill=(255, 255, 255, 220))
        os.makedirs(os.path.dirname(path) or ".", exist_ok=True)
        im.save(path, quality=92)
        return True
    except Exception as e:
        logger.error(f"Procedural thumbnail generation failed: {e}")
        return False
class ArtworkGenerator:
    def __init__(self):
        self.client = None
        if HAS_CLOUDFLARE:
            self.client = CloudflareAIClient()
        self.client_available = bool(self.client and self.client.available)

    def generate_cover(
        self,
        style: str,
        title: str,
        seed: int,
        out_path: str,
    ) -> Tuple[bool, str]:
        provider = "procedural"
        prompt = make_prompt(style, title, seed)

        if self.client_available:
            try:
                img_bytes = self.client.generate_image(prompt, width=1024, height=1024)
                im = Image.open(io.BytesIO(img_bytes)).convert("RGB")
                im = im.resize((1024, 1024))
                os.makedirs(os.path.dirname(out_path) or ".", exist_ok=True)
                im.save(out_path, quality=95)
                logger.info(f"Cloudflare cover art generated: {out_path}")
                return True, "cloudflare"
            except CloudflareAIError as e:
                logger.warning(f"Cloudflare cover generation failed: {e}. Falling back to procedural.")

        if make_procedural_cover(out_path, style, title):
            return True, "procedural"
        return False, "failed"

    def generate_thumbnail(
        self,
        style: str,
        title: str,
        cover_path: Optional[str],
        out_path: str,
    ) -> Tuple[bool, str]:
        provider = "procedural"
        if self.client_available and cover_path and os.path.exists(cover_path):
            try:
                prompt = make_prompt(style, title, seed=0)
                img_bytes = self.client.generate_image(prompt, width=1280, height=720)
                im = Image.open(io.BytesIO(img_bytes)).convert("RGB")
                im = im.resize((1280, 720))
                d = ImageDraw.Draw(im, "RGBA")
                d.rounded_rectangle([60, 560, 1220, 690], radius=30, fill=(0, 0, 0, 100))
                f = _font(64, bold=True)
                bbox = d.textbbox((0, 0), title, font=f)
                tw = bbox[2] - bbox[0]
                d.text(((1280 - tw) / 2, 575), title, font=f,
                       fill=(255, 255, 255, 240))
                f2 = _font(32)
                d.text((100, 20), "QUIET FREQUENCIES", font=f2,
                       fill=(255, 255, 255, 220))
                os.makedirs(os.path.dirname(out_path) or ".", exist_ok=True)
                im.save(out_path, quality=92)
                return True, "cloudflare"
            except CloudflareAIError as e:
                logger.warning(f"Cloudflare thumbnail failed: {e}. Falling back.")

        if cover_path and os.path.exists(cover_path):
            try:
                im = Image.open(cover_path).convert("RGB").resize((700, 700))
                bg = Image.new("RGB", (1280, 720))
                pal = _PALETTES.get(style, ((20, 30, 60), (60, 90, 140)))
                bg = _gradient((1280, 720), pal[0], pal[1])
                bg.paste(im, ((1280 - 700) // 2, 10))
                d = ImageDraw.Draw(bg, "RGBA")
                d.rounded_rectangle([60, 560, 1220, 690], radius=30, fill=(0, 0, 0, 100))
                f = _font(64, bold=True)
                bbox = d.textbbox((0, 0), title, font=f)
                tw = bbox[2] - bbox[0]
                d.text(((1280 - tw) / 2, 575), title, font=f,
                       fill=(255, 255, 255, 240))
                f2 = _font(32)
                d.text((100, 20), "QUIET FREQUENCIES", font=f2,
                       fill=(255, 255, 255, 220))
                os.makedirs(os.path.dirname(out_path) or ".", exist_ok=True)
                bg.save(out_path, quality=92)
                return True, "procedural"
            except Exception as e:
                logger.error(f"Procedural thumbnail from cover failed: {e}")
        if make_procedural_thumbnail(out_path, style, title):
            return True, "procedural"
        return False, "failed"


