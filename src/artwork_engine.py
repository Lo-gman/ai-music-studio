"""
AI Music Studio - AI Artwork Generation Engine
===============================================
Generates unique, theme-matched album covers and YouTube thumbnails using:

  1. Cloudflare Workers AI  (@cf/black-forest-labs/flux-1-schnell)
     Free tier: 10,000 Neurons/day (~333 image generations/day)
     Auth: CLOUDFLARE_ACCOUNT_ID + CLOUDFLARE_API_TOKEN env vars
     Returns: raw binary (JPEG/PNG) in response body
     Commercial use: allowed on all tiers

  2. Procedural Pillow fallback (always available, no credentials)
     Generates cinematic atmospheric landscapes with gradients, particles,
     geometric shapes, fog, stars, moon, rain, forest, ocean, city, mountain
     scenes matched to each music style.

Workflow:
  build_artwork_prompt()  → rich text prompt from composition metadata
  generate_cover_ai()     → Cloudflare (primary) → procedural (fallback)
  make_thumbnail()        → 1280×720 from cover + Pillow text overlay
  generate_artwork()      → full pipeline entry point for music_studio.py
"""

import base64
import io
import json
import math
import os
import random
import time
import urllib.error
import urllib.request

import numpy as np

try:
    from PIL import Image, ImageDraw, ImageFilter, ImageFont
    HAS_PIL = True
except ImportError:
    HAS_PIL = False

# ---------------------------------------------------------------------------
# Constants
# ---------------------------------------------------------------------------

CLOUDFLARE_API_BASE = "https://api.cloudflare.com/client/v4/accounts/{account_id}/ai/run/{model}"

# Best free model for cinematic artwork: fast, high quality, 1024×1024 capable
CF_MODEL_PRIMARY   = "@cf/black-forest-labs/flux-1-schnell"
CF_MODEL_FALLBACK  = "@cf/bytedance/stable-diffusion-xl-lightning"

COVER_SIZE      = (1024, 1024)   # Square cover for album art
THUMBNAIL_SIZE  = (1280, 720)    # YouTube standard
REQUEST_TIMEOUT = 45             # seconds
MAX_RETRIES     = 2

# ---------------------------------------------------------------------------
# Style → artwork visual profiles
# ---------------------------------------------------------------------------

STYLE_ARTWORK = {
    "deep_focus": {
        "scene": "minimalist dark studio desk, single lamp glowing warm amber, rain streaking tall windows, misty city at night, cool deep blue atmosphere, shallow depth of field",
        "mood": "focused, meditative, serene",
        "palette": "midnight blue, slate grey, amber warm",
        "elements": "rain, fog, city lights bokeh, condensation on glass",
        "time": "late night",
        "lighting": "single point warm lamplight, cool moonlight from window",
    },
    "lofi_instrumental": {
        "scene": "cozy bedroom study with vinyl records, warm Edison bulb, cassette tapes, stacked books, overflowing coffee mug, autumn leaves outside the window",
        "mood": "nostalgic, warm, intimate",
        "palette": "amber orange, dusty brown, cream, muted green",
        "elements": "vinyl texture, grain, analog warmth, coffee steam",
        "time": "late evening",
        "lighting": "warm Edison bulb, golden hour window light",
    },
    "piano_ambient": {
        "scene": "grand piano in an empty concert hall, shafts of ethereal light through tall arched windows, marble floors reflecting light, long exposure motion blur",
        "mood": "contemplative, majestic, still",
        "palette": "ivory white, pale gold, shadow grey",
        "elements": "piano keys, sheet music, dust motes in light beams",
        "time": "golden hour",
        "lighting": "cathedral window light, soft volumetric rays",
    },
    "concentration": {
        "scene": "abstract dark geometric architecture, repeating infinite corridor, perspective vanishing point, cool blue neon edge lighting, clean minimal brutalist structure",
        "mood": "focused, structured, intense",
        "palette": "charcoal, electric blue, white",
        "elements": "geometry, symmetry, clean lines, depth",
        "time": "timeless",
        "lighting": "neon edge lighting, contrast shadows",
    },
    "deep_sleep": {
        "scene": "ultra-calm mountain lake at 3am, perfectly still mirror-like water reflecting infinite stars, bioluminescent plankton glow, dense pine forest silhouettes, long exposure night sky",
        "mood": "transcendental, weightless, infinite",
        "palette": "deep navy, indigo, silver, midnight black",
        "elements": "stars, Milky Way, still water, reflection, pine silhouettes",
        "time": "3am",
        "lighting": "moonlight only, starlight, faint aurora",
    },
    "soft_piano": {
        "scene": "moonlit bedroom window with white lace curtain gently swaying, single candle on the sill, flower petals scattered on wooden floor, soft mist outside",
        "mood": "gentle, tender, dreamy",
        "palette": "soft white, pale lavender, candlelight yellow",
        "elements": "moonlight, candle, curtain, petals, mist",
        "time": "midnight",
        "lighting": "moonlight through curtain, single candle",
    },
    "rain_atmosphere": {
        "scene": "cobblestone street in a European village in heavy rainfall, neon signs reflecting in puddles, umbrellas, warm cafe glow through fogged windows, overcast grey sky",
        "mood": "melancholic, cozy, introspective",
        "palette": "slate grey, cobalt, neon pink and yellow reflection, dark blue",
        "elements": "rain, puddles, cobblestones, neon reflection, fog",
        "time": "rainy evening",
        "lighting": "neon signs, cafe window glow, diffused overcast",
    },
    "ocean_nature": {
        "scene": "dramatic coastal cliff at sunrise, waves crashing below, sea spray, golden pink sky with layers of cloud, tidepools, seabirds in silhouette",
        "mood": "expansive, free, elemental",
        "palette": "ocean teal, coral pink, sky gold, seafoam white",
        "elements": "waves, cliff, sea spray, sunrise sky, birds",
        "time": "sunrise",
        "lighting": "golden hour rim light, natural diffused",
    },
    "relaxing_electronic": {
        "scene": "futuristic floating island in purple sky, synthwave grid landscape below, neon aurora overhead, geometric crystal formations, holographic waterfall",
        "mood": "otherworldly, dreamlike, digital serenity",
        "palette": "purple, cyan, neon pink, electric blue",
        "elements": "synthwave grid, aurora, crystals, neon, floating islands",
        "time": "endless twilight",
        "lighting": "neon ambient, aurora glow, synthwave sunset",
    },
    "lofi_chill": {
        "scene": "rooftop garden in a neon-lit city, lofi cat sitting on ledge watching rain, potted plants, string lights, misty skyline at dusk, cozy blanket and warm tea",
        "mood": "relaxed, urban warmth, peaceful nostalgia",
        "palette": "muted coral, warm grey, soft neon yellow, forest green",
        "elements": "cat, plants, string lights, city skyline, rain, rooftop",
        "time": "dusk",
        "lighting": "string lights, city glow, soft dusk sky",
    },
    "dreamy_ambient": {
        "scene": "enchanted misty forest with glowing luminescent flowers, fireflies drifting between ancient trees, soft golden light from an unseen source, petals floating in still air",
        "mood": "magical, surreal, weightless",
        "palette": "deep forest green, luminous gold, lavender, peach",
        "elements": "glowing flowers, fireflies, mist, ancient trees, floating petals",
        "time": "eternal twilight",
        "lighting": "bioluminescence, dappled golden light, firefly glow",
    },
    "jazzy_background": {
        "scene": "intimate jazz club with exposed brick, dim warm spotlights on a small stage, smoke curling from a cigarette, brass instruments gleaming, mid-century vintage aesthetic",
        "mood": "sophisticated, smoky, intimate",
        "palette": "rich brown, gold brass, deep red, cream",
        "elements": "brass instruments, brick, dim spotlights, smoke, wood",
        "time": "late evening",
        "lighting": "warm stage spotlights, low ambient bar lighting",
    },
}

# Default for unknown styles
_DEFAULT_ARTWORK = {
    "scene": "serene atmospheric landscape with layers of mist, soft gradient sky, natural tranquility",
    "mood": "calm, meditative",
    "palette": "cool blue, grey, soft white",
    "elements": "mist, sky, nature",
    "time": "twilight",
    "lighting": "diffused natural light",
}

# ---------------------------------------------------------------------------
# Prompt builder
# ---------------------------------------------------------------------------

def build_artwork_prompt(style, title, category, description, seed=None):
    """
    Build a rich, theme-specific text-to-image prompt from composition metadata.
    Returns (positive_prompt, negative_prompt).
    """
    profile = STYLE_ARTWORK.get(style, _DEFAULT_ARTWORK)

    positive = (
        f"{profile['scene']}, "
        f"mood: {profile['mood']}, "
        f"color palette: {profile['palette']}, "
        f"visual elements: {profile['elements']}, "
        f"time of day: {profile['time']}, "
        f"lighting: {profile['lighting']}, "
        f"cinematic photography, atmospheric depth, ultra-detailed, "
        f"professional album cover art, 8k resolution, "
        f"shallow depth of field, volumetric lighting, photorealistic"
    )

    negative = (
        "text, letters, words, watermark, logo, signature, title, caption, "
        "ugly, blurry, low quality, oversaturated, cartoon, anime, drawing, "
        "painting, sketch, illustration, people, faces, hands, body parts, "
        "distorted, deformed, bad anatomy, busy cluttered composition, "
        "stock photo, generic, cliché"
    )

    return positive, negative


# ---------------------------------------------------------------------------
# Cloudflare Workers AI provider
# ---------------------------------------------------------------------------

def _cf_credentials():
    """Return (account_id, api_token) from env, or (None, None) if missing."""
    account_id = os.environ.get("CLOUDFLARE_ACCOUNT_ID", "").strip()
    api_token  = os.environ.get("CLOUDFLARE_API_TOKEN", "").strip()
    if account_id and api_token:
        return account_id, api_token
    return None, None


def _cf_generate(prompt, negative_prompt, model, account_id, api_token,
                 width=1024, height=1024, num_steps=8, seed=None):
    """
    Call Cloudflare Workers AI text-to-image.
    Returns raw image bytes (JPEG or PNG), or raises an exception.

    Free tier: 10,000 Neurons/day. flux-1-schnell costs ~30 Neurons/image → ~333 imgs/day.
    Response body is raw binary image data (not JSON).
    """
    url = CLOUDFLARE_API_BASE.format(account_id=account_id, model=model)

    payload = {
        "prompt": prompt,
        "negative_prompt": negative_prompt,
        "width": width,
        "height": height,
        "num_steps": num_steps,
    }
    if seed is not None:
        payload["seed"] = int(seed) % (2**31)

    body = json.dumps(payload).encode("utf-8")
    req = urllib.request.Request(
        url,
        data=body,
        headers={
            "Authorization": f"Bearer {api_token}",
            "Content-Type": "application/json",
        },
        method="POST",
    )

    try:
        with urllib.request.urlopen(req, timeout=REQUEST_TIMEOUT) as resp:
            img_bytes = resp.read()

        # Validate it's actually an image
        if img_bytes[:2] == b"\xff\xd8":   # JPEG magic
            return img_bytes, "jpeg"
        if img_bytes[:4] == b"\x89PNG":    # PNG magic
            return img_bytes, "png"

        # Sometimes CF wraps in JSON with base64
        try:
            parsed = json.loads(img_bytes)
            if parsed.get("success") and parsed.get("result"):
                img_b64 = parsed["result"].get("image", "")
                decoded = base64.b64decode(img_b64)
                fmt = "png" if decoded[:4] == b"\x89PNG" else "jpeg"
                return decoded, fmt
        except (json.JSONDecodeError, KeyError, ValueError):
            pass

        raise ValueError(f"Response is not a valid image (got {len(img_bytes)} bytes, "
                         f"starts with: {img_bytes[:8].hex()})")

    except urllib.error.HTTPError as e:
        body = e.read()
        try:
            err = json.loads(body)
            msgs = [er.get("message", "") for er in err.get("errors", [])]
            raise RuntimeError(f"Cloudflare API HTTP {e.code}: {'; '.join(msgs)}")
        except (json.JSONDecodeError, TypeError):
            raise RuntimeError(f"Cloudflare API HTTP {e.code}: {body[:200].decode('utf-8', errors='replace')}")


def generate_cover_cloudflare(prompt, negative_prompt, out_path,
                               width=1024, height=1024, seed=None, retries=MAX_RETRIES):
    """
    Try Cloudflare Workers AI with retry on transient errors.
    Returns (True, provider_info) on success, or (False, error_msg) on failure.
    """
    account_id, api_token = _cf_credentials()
    if not account_id:
        return False, "CLOUDFLARE_ACCOUNT_ID or CLOUDFLARE_API_TOKEN not set"

    models = [CF_MODEL_PRIMARY, CF_MODEL_FALLBACK]
    for model in models:
        for attempt in range(1, retries + 1):
            try:
                print(f"[Artwork] Cloudflare {model.split('/')[-1]} attempt {attempt}/{retries}...")
                img_bytes, fmt = _cf_generate(
                    prompt, negative_prompt, model, account_id, api_token,
                    width=width, height=height, num_steps=8, seed=seed
                )
                # Validate size
                img = Image.open(io.BytesIO(img_bytes))
                if img.size[0] < 128 or img.size[1] < 128:
                    raise ValueError(f"Image too small: {img.size}")

                # Save as JPEG for consistency
                if img.mode != "RGB":
                    img = img.convert("RGB")
                img.save(out_path, "JPEG", quality=95)

                provider_info = {
                    "provider": "cloudflare_workers_ai",
                    "model": model,
                    "size": list(img.size),
                    "attempt": attempt,
                }
                print(f"[Artwork] ✅ Cloudflare success: {img.size[0]}×{img.size[1]}")
                return True, provider_info

            except RuntimeError as e:
                msg = str(e)
                # Rate limit or quota exhaustion → stop immediately, don't retry
                if "10006" in msg or "quota" in msg.lower() or "rate limit" in msg.lower():
                    print(f"[Artwork] ⚠ Cloudflare quota/rate-limit: {msg}")
                    return False, f"quota_exhausted: {msg}"
                print(f"[Artwork] ✗ Cloudflare attempt {attempt} failed: {msg}")
                if attempt < retries:
                    time.sleep(2 ** attempt)  # exponential backoff

            except Exception as e:
                print(f"[Artwork] ✗ Cloudflare attempt {attempt} error: {e}")
                if attempt < retries:
                    time.sleep(2 ** attempt)

    return False, f"All {retries} Cloudflare attempts failed"


# ---------------------------------------------------------------------------
# Procedural artwork fallback engine
# ---------------------------------------------------------------------------

def _smooth_noise(rng, w, h, scale=4):
    """Generate smooth 2D Perlin-like noise for natural gradients."""
    small = rng.random((h // scale + 2, w // scale + 2)).astype(np.float32)
    img_small = Image.fromarray((small * 255).astype(np.uint8), "L")
    img_big = img_small.resize((w, h), Image.BILINEAR)
    arr = np.array(img_big, dtype=np.float32) / 255.0
    return arr


def _draw_stars(draw, rng, w, h, count=120, brightness_range=(150, 255)):
    """Draw random stars with varying brightness and size."""
    for _ in range(count):
        x = int(rng.integers(0, w))
        y = int(rng.integers(0, h // 2))
        b = int(rng.integers(*brightness_range))
        r = rng.choice([1, 1, 1, 2])
        draw.ellipse((x - r, y - r, x + r, y + r), fill=(b, b, b + 20))


def _draw_rain(draw, rng, w, h, intensity=80):
    """Draw diagonal rain streaks."""
    for _ in range(intensity):
        x = int(rng.integers(0, w))
        y = int(rng.integers(0, h))
        length = int(rng.integers(15, 35))
        alpha = int(rng.integers(60, 130))
        draw.line([(x, y), (x - length // 3, y + length)],
                  fill=(180, 200, 220, alpha), width=1)


def _draw_fog_layer(img, rng, w, h, opacity=0.25, color=(200, 210, 230)):
    """Add a soft fog overlay using a blurred noise layer."""
    noise = _smooth_noise(rng, w, h, scale=8)
    fog_arr = np.zeros((h, w, 4), dtype=np.uint8)
    fog_arr[:, :, 0] = color[0]
    fog_arr[:, :, 1] = color[1]
    fog_arr[:, :, 2] = color[2]
    fog_arr[:, :, 3] = (noise * opacity * 255).astype(np.uint8)
    fog_layer = Image.fromarray(fog_arr, "RGBA")
    base = img.convert("RGBA")
    base = Image.alpha_composite(base, fog_layer)
    return base.convert("RGB")


def _draw_mountain_silhouette(draw, rng, w, h, color=(10, 20, 40)):
    """Draw layered mountain silhouettes at the bottom of frame."""
    for layer in range(3):
        pts = [(0, h)]
        x = 0
        y_base = h - int(h * (0.15 + layer * 0.08))
        while x < w:
            x += int(rng.integers(30, 90))
            dy = int(rng.integers(-60, 80))
            pts.append((min(x, w), max(h // 3, y_base + dy)))
        pts.append((w, h))
        shade = tuple(max(0, c + layer * 15) for c in color)
        draw.polygon(pts, fill=shade)


def _draw_forest_silhouette(draw, rng, w, h, color=(5, 25, 15)):
    """Draw pine tree silhouettes along the bottom."""
    tree_color = tuple(max(0, c + 10) for c in color)
    for _ in range(int(w / 18)):
        x = int(rng.integers(0, w))
        tree_h = int(rng.integers(h // 5, h // 2))
        y_base = h - int(rng.integers(10, 50))
        # Simple pine tree triangle
        pts = [
            (x, y_base - tree_h),
            (x - tree_h // 3, y_base),
            (x + tree_h // 3, y_base),
        ]
        draw.polygon(pts, fill=tree_color)


def _draw_city_lights(draw, rng, w, h):
    """Draw distant city light bokeh blobs."""
    for _ in range(60):
        x = int(rng.integers(0, w))
        y = int(rng.integers(int(h * 0.45), int(h * 0.75)))
        r = int(rng.integers(2, 8))
        colors = [(255, 180, 80), (200, 220, 255), (255, 120, 80), (100, 200, 255)]
        c = colors[int(rng.integers(0, len(colors)))]
        alpha = int(rng.integers(80, 200))
        draw.ellipse((x - r, y - r, x + r, y + r),
                     fill=(c[0], c[1], c[2]))


def _draw_moon(draw, cx, cy, radius=45, phase="full"):
    """Draw a soft glowing moon."""
    # Glow rings
    for glow_r in [radius + 20, radius + 10, radius]:
        alpha = max(10, 60 - (glow_r - radius) * 2)
        draw.ellipse((cx - glow_r, cy - glow_r, cx + glow_r, cy + glow_r),
                     fill=(220, 230, 255))
    # Moon disk
    draw.ellipse((cx - radius, cy - radius, cx + radius, cy + radius),
                 fill=(245, 248, 255))


def _draw_water_reflection(draw, rng, w, h, sky_colors):
    """Draw shimmering water/lake reflection in lower half."""
    for y in range(int(h * 0.6), h):
        t = (y - h * 0.6) / (h * 0.4)
        # Interpolate base color darker toward bottom
        c = tuple(max(0, int(sky_colors[k] * (1 - t * 0.7))) for k in range(3))
        # Shimmer
        shimmer = int(rng.integers(-8, 8))
        cr = min(255, max(0, c[0] + shimmer))
        cg = min(255, max(0, c[1] + shimmer))
        cb = min(255, max(0, c[2] + shimmer))
        draw.line([(0, y), (w, y)], fill=(cr, cg, cb))


def _make_sky_gradient(draw, w, h, top_color, bottom_color, mid_color=None, mid_pos=0.4):
    """Draw a smooth sky gradient across the full image."""
    for y in range(h):
        t = y / (h - 1)
        if mid_color and t < mid_pos:
            # Top → mid
            s = t / mid_pos
            r = int(top_color[0] * (1 - s) + mid_color[0] * s)
            g = int(top_color[1] * (1 - s) + mid_color[1] * s)
            b = int(top_color[2] * (1 - s) + mid_color[2] * s)
        else:
            # Mid → bottom
            if mid_color:
                s = (t - mid_pos) / (1 - mid_pos)
                r = int(mid_color[0] * (1 - s) + bottom_color[0] * s)
                g = int(mid_color[1] * (1 - s) + bottom_color[1] * s)
                b = int(mid_color[2] * (1 - s) + bottom_color[2] * s)
            else:
                r = int(top_color[0] * (1 - t) + bottom_color[0] * t)
                g = int(top_color[1] * (1 - t) + bottom_color[1] * t)
                b = int(top_color[2] * (1 - t) + bottom_color[2] * t)
        draw.line([(0, y), (w, y)], fill=(r, g, b))


PROCEDURAL_SCENES = {
    "deep_focus": {
        "sky_top": (8, 15, 35),
        "sky_mid": (20, 35, 60),
        "sky_bot": (40, 55, 80),
        "elements": ["stars_sparse", "city_lights", "mountain", "fog"],
    },
    "lofi_instrumental": {
        "sky_top": (30, 20, 10),
        "sky_mid": (60, 40, 20),
        "sky_bot": (90, 65, 35),
        "elements": ["forest", "fog", "warm_glow"],
    },
    "piano_ambient": {
        "sky_top": (200, 190, 170),
        "sky_mid": (230, 215, 185),
        "sky_bot": (255, 240, 210),
        "elements": ["mountain", "light_shafts"],
    },
    "concentration": {
        "sky_top": (5, 5, 15),
        "sky_mid": (10, 15, 40),
        "sky_bot": (5, 10, 30),
        "elements": ["geometry", "neon_edges"],
    },
    "deep_sleep": {
        "sky_top": (2, 5, 20),
        "sky_mid": (5, 10, 40),
        "sky_bot": (10, 20, 55),
        "elements": ["stars_dense", "mountain", "water_reflection", "aurora"],
    },
    "soft_piano": {
        "sky_top": (20, 15, 35),
        "sky_mid": (50, 40, 70),
        "sky_bot": (80, 65, 100),
        "elements": ["stars_sparse", "moon", "fog", "forest"],
    },
    "rain_atmosphere": {
        "sky_top": (30, 35, 45),
        "sky_mid": (50, 55, 65),
        "sky_bot": (70, 75, 85),
        "elements": ["rain", "fog", "city_lights"],
    },
    "ocean_nature": {
        "sky_top": (200, 120, 60),
        "sky_mid": (220, 170, 110),
        "sky_bot": (60, 100, 140),
        "elements": ["mountain", "water_reflection"],
    },
    "relaxing_electronic": {
        "sky_top": (20, 5, 60),
        "sky_mid": (60, 10, 100),
        "sky_bot": (10, 20, 80),
        "elements": ["stars_sparse", "aurora", "neon_edges"],
    },
    "lofi_chill": {
        "sky_top": (25, 20, 35),
        "sky_mid": (55, 45, 65),
        "sky_bot": (90, 70, 85),
        "elements": ["city_lights", "rain", "fog"],
    },
    "dreamy_ambient": {
        "sky_top": (15, 10, 30),
        "sky_mid": (40, 30, 65),
        "sky_bot": (70, 55, 90),
        "elements": ["stars_sparse", "forest", "fog", "fireflies"],
    },
    "jazzy_background": {
        "sky_top": (30, 15, 5),
        "sky_mid": (60, 30, 10),
        "sky_bot": (90, 50, 20),
        "elements": ["warm_glow", "city_lights"],
    },
}

_DEFAULT_SCENE = {
    "sky_top": (10, 20, 40),
    "sky_mid": (20, 35, 60),
    "sky_bot": (40, 60, 85),
    "elements": ["stars_sparse", "mountain", "fog"],
}


def generate_cover_procedural(style, title, out_path, seed=None, size=COVER_SIZE):
    """
    Sophisticated Pillow-based procedural cover generator.
    Creates themed atmospheric landscapes matched to each music style.
    Returns True on success.
    """
    if not HAS_PIL:
        return False

    rng = np.random.default_rng(seed if seed is not None else 2026)
    w, h = size
    scene = PROCEDURAL_SCENES.get(style, _DEFAULT_SCENE)

    # Base sky gradient
    img = Image.new("RGB", (w, h))
    draw = ImageDraw.Draw(img)
    _make_sky_gradient(draw, w, h,
                       scene["sky_top"],
                       scene["sky_bot"],
                       mid_color=scene.get("sky_mid"))

    elements = scene.get("elements", [])

    # Layered scene elements (order matters: back to front)
    if "stars_dense" in elements:
        draw = ImageDraw.Draw(img)
        _draw_stars(draw, rng, w, h, count=250, brightness_range=(180, 255))
    elif "stars_sparse" in elements:
        draw = ImageDraw.Draw(img)
        _draw_stars(draw, rng, w, h, count=90, brightness_range=(140, 220))

    if "aurora" in elements:
        aurora_layer = Image.new("RGBA", (w, h), (0, 0, 0, 0))
        ad = ImageDraw.Draw(aurora_layer)
        for i in range(8):
            y_base = int(h * rng.uniform(0.1, 0.4))
            wave_col = [
                (80, 200, 120, 60), (60, 180, 200, 55),
                (120, 80, 200, 50), (100, 220, 180, 65),
            ][i % 4]
            pts = []
            for xi in range(0, w + 50, 50):
                dy = int(rng.integers(-30, 30))
                pts.append((xi, y_base + i * 12 + dy))
            for xi in range(w, -50, -50):
                pts.append((xi, y_base + i * 12 + 40))
            ad.polygon(pts, fill=wave_col)
        img = Image.alpha_composite(img.convert("RGBA"), aurora_layer).convert("RGB")
        draw = ImageDraw.Draw(img)

    if "water_reflection" in elements:
        draw = ImageDraw.Draw(img)
        base_color = scene["sky_bot"]
        _draw_water_reflection(draw, rng, w, h, base_color)

    if "mountain" in elements:
        draw = ImageDraw.Draw(img)
        _draw_mountain_silhouette(draw, rng, w, h,
                                  color=(scene["sky_top"][0] + 5,
                                         scene["sky_top"][1] + 5,
                                         scene["sky_top"][2] + 10))

    if "forest" in elements:
        draw = ImageDraw.Draw(img)
        _draw_forest_silhouette(draw, rng, w, h,
                                color=(max(0, scene["sky_top"][0] - 5),
                                       scene["sky_top"][1] + 15,
                                       max(0, scene["sky_top"][2] - 5)))

    if "city_lights" in elements:
        city_layer = Image.new("RGBA", (w, h), (0, 0, 0, 0))
        cd = ImageDraw.Draw(city_layer)
        _draw_city_lights(cd, rng, w, h)
        city_blurred = city_layer.filter(ImageFilter.GaussianBlur(radius=3))
        img = Image.alpha_composite(img.convert("RGBA"), city_blurred).convert("RGB")
        draw = ImageDraw.Draw(img)

    if "fog" in elements:
        fog_color = (
            min(255, scene["sky_bot"][0] + 40),
            min(255, scene["sky_bot"][1] + 40),
            min(255, scene["sky_bot"][2] + 40),
        )
        img = _draw_fog_layer(img, rng, w, h, opacity=0.30, color=fog_color)
        draw = ImageDraw.Draw(img)

    if "rain" in elements:
        rain_layer = Image.new("RGBA", (w, h), (0, 0, 0, 0))
        rd = ImageDraw.Draw(rain_layer)
        _draw_rain(rd, rng, w, h, intensity=100)
        img = Image.alpha_composite(img.convert("RGBA"), rain_layer).convert("RGB")
        draw = ImageDraw.Draw(img)

    if "fireflies" in elements:
        ff_layer = Image.new("RGBA", (w, h), (0, 0, 0, 0))
        fd = ImageDraw.Draw(ff_layer)
        for _ in range(40):
            fx = int(rng.integers(0, w))
            fy = int(rng.integers(int(h * 0.3), h))
            fr = int(rng.integers(2, 5))
            fa = int(rng.integers(80, 200))
            fc = [(255, 230, 80), (180, 255, 100), (220, 255, 150)][int(rng.integers(0, 3))]
            fd.ellipse((fx - fr, fy - fr, fx + fr, fy + fr), fill=(*fc, fa))
        ff_blurred = ff_layer.filter(ImageFilter.GaussianBlur(radius=2))
        img = Image.alpha_composite(img.convert("RGBA"), ff_blurred).convert("RGB")
        draw = ImageDraw.Draw(img)

    if "moon" in elements:
        draw = ImageDraw.Draw(img)
        mx = int(w * rng.uniform(0.65, 0.85))
        my = int(h * rng.uniform(0.1, 0.25))
        _draw_moon(draw, mx, my, radius=int(min(w, h) * 0.045))

    if "light_shafts" in elements:
        shaft_layer = Image.new("RGBA", (w, h), (0, 0, 0, 0))
        sd = ImageDraw.Draw(shaft_layer)
        for i in range(5):
            angle = rng.uniform(-0.3, 0.3)
            sx = int(w * rng.uniform(0.2, 0.8))
            pts = [
                (sx - 20, 0),
                (sx + 20, 0),
                (int(sx + 300 * math.sin(angle + 0.5)), h),
                (int(sx - 100 * math.sin(angle - 0.5)), h),
            ]
            sd.polygon(pts, fill=(255, 240, 200, 15))
        shaft_blur = shaft_layer.filter(ImageFilter.GaussianBlur(radius=8))
        img = Image.alpha_composite(img.convert("RGBA"), shaft_blur).convert("RGB")
        draw = ImageDraw.Draw(img)

    if "geometry" in elements:
        draw = ImageDraw.Draw(img)
        for i in range(12):
            x = w // 2
            y = h // 2
            r = int(h * (0.1 + i * 0.045))
            sides = [3, 4, 6, 8][i % 4]
            pts = []
            for s in range(sides):
                angle = 2 * math.pi * s / sides + (i * 0.1)
                pts.append((x + int(r * math.cos(angle)), y + int(r * math.sin(angle))))
            col = (0, 40 + i * 10, 80 + i * 8)
            draw.polygon(pts, outline=col)

    if "neon_edges" in elements:
        draw = ImageDraw.Draw(img)
        neon_colors = [(0, 200, 255), (200, 0, 255), (0, 255, 180)]
        for i in range(6):
            nc = neon_colors[i % len(neon_colors)]
            y_pos = int(h * (0.4 + i * 0.08))
            draw.line([(0, y_pos), (w, y_pos)], fill=nc, width=1)
        img = img.filter(ImageFilter.GaussianBlur(radius=0.5))

    if "warm_glow" in elements:
        glow_layer = Image.new("RGBA", (w, h), (0, 0, 0, 0))
        gd = ImageDraw.Draw(glow_layer)
        gx = int(w * rng.uniform(0.3, 0.7))
        gy = int(h * rng.uniform(0.4, 0.7))
        for gr in [120, 80, 50, 30]:
            alpha = max(5, 50 - gr // 3)
            gd.ellipse((gx - gr, gy - gr, gx + gr, gy + gr),
                       fill=(255, 180, 80, alpha))
        glow_blur = glow_layer.filter(ImageFilter.GaussianBlur(radius=15))
        img = Image.alpha_composite(img.convert("RGBA"), glow_blur).convert("RGB")

    # Final gentle vignette
    vignette = Image.new("RGBA", (w, h), (0, 0, 0, 0))
    vd = ImageDraw.Draw(vignette)
    for r in range(min(w, h) // 2, 0, -3):
        alpha = max(0, int((1 - (r / (min(w, h) / 2))) * 100))
        vd.ellipse((w // 2 - r, h // 2 - r, w // 2 + r, h // 2 + r),
                   fill=(0, 0, 0, 0), outline=(0, 0, 0, alpha))
    img = Image.alpha_composite(img.convert("RGBA"), vignette).convert("RGB")

    img.save(out_path, "JPEG", quality=95)
    print(f"[Artwork] ✅ Procedural cover saved: {out_path}")
    return True


# ---------------------------------------------------------------------------
# Thumbnail compositor
# ---------------------------------------------------------------------------

def _load_font(size):
    """Try system fonts in order; fall back to PIL default."""
    font_candidates = [
        "/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf",
        "/usr/share/fonts/truetype/liberation/LiberationSans-Bold.ttf",
        "/usr/share/fonts/truetype/ubuntu/Ubuntu-B.ttf",
        "/usr/share/fonts/truetype/freefont/FreeSansBold.ttf",
        "C:/Windows/Fonts/arialbd.ttf",
        "C:/Windows/Fonts/calibrib.ttf",
        "C:/Windows/Fonts/verdanab.ttf",
    ]
    for path in font_candidates:
        if os.path.isfile(path):
            try:
                return ImageFont.truetype(path, size)
            except OSError:
                continue
    return ImageFont.load_default()


def make_thumbnail(cover_path, out_path, title, style,
                   channel_name="Quiet Frequencies"):
    """
    Create a 1280×720 YouTube thumbnail from the cover image.
    Adds: title text, channel branding, subtle gradient overlay.
    Returns True on success.
    """
    if not HAS_PIL or not os.path.isfile(cover_path):
        return False

    cover = Image.open(cover_path).convert("RGB")
    thumb = cover.resize(THUMBNAIL_SIZE, Image.LANCZOS)
    w, h = THUMBNAIL_SIZE

    overlay = Image.new("RGBA", (w, h), (0, 0, 0, 0))
    od = ImageDraw.Draw(overlay)

    # Dark gradient at bottom for text legibility
    for y in range(h):
        t = max(0, (y - h * 0.55) / (h * 0.45))
        alpha = int(t * 160)
        od.line([(0, y), (w, y)], fill=(0, 0, 0, alpha))

    # Thin gradient at top for channel name
    for y in range(int(h * 0.15)):
        alpha = int((1 - y / (h * 0.15)) * 100)
        od.line([(0, y), (w, y)], fill=(0, 0, 0, alpha))

    thumb = Image.alpha_composite(thumb.convert("RGBA"), overlay).convert("RGB")
    td = ImageDraw.Draw(thumb)

    # Channel name (top left)
    font_sm = _load_font(26)
    td.text((30, 22), channel_name.upper(), font=font_sm,
            fill=(220, 230, 240))

    # Title (bottom, large)
    font_lg = _load_font(62)
    font_md = _load_font(42)

    # Word-wrap title to 2 lines max
    words = title.split()
    lines = []
    current = ""
    for word in words:
        test = (current + " " + word).strip()
        # Approximate: 18 chars per line at size 62
        if len(test) > 18 and current:
            lines.append(current)
            current = word
        else:
            current = test
    if current:
        lines.append(current)
    lines = lines[:2]  # Max 2 lines

    y_text = h - 30 - len(lines) * 70
    for i, line in enumerate(lines):
        # Drop shadow
        font_use = font_lg if i == 0 else font_md
        td.text((32, y_text + i * 68 + 2), line, font=font_use, fill=(0, 0, 0, 180))
        td.text((30, y_text + i * 68), line, font=font_use, fill=(255, 255, 255))

    # Style tag bottom-right
    font_tag = _load_font(22)
    tag = f"#{style.replace('_', '')} #ambientmusic"
    td.text((w - 320, h - 32), tag, font=font_tag, fill=(180, 200, 220))

    thumb.save(out_path, "JPEG", quality=92)
    print(f"[Artwork] ✅ Thumbnail saved: {out_path}")
    return True


# ---------------------------------------------------------------------------
# Main entry point: generate_artwork()
# ---------------------------------------------------------------------------

def generate_artwork(style, title, category, description, seed=None,
                     out_cover=None, out_thumbnail=None,
                     channel_name="Quiet Frequencies"):
    """
    Full artwork pipeline entry point called by music_studio.py.

    Priority:
      1. Cloudflare Workers AI (if credentials present)
      2. Procedural Pillow fallback (always)

    Returns a dict with:
      cover, thumbnail, provider, model, prompt, success, error
    """
    if not HAS_PIL:
        return {"success": False, "error": "Pillow not installed", "provider": "none"}

    out_cover = out_cover or "output/cover.jpg"
    out_thumbnail = out_thumbnail or "output/thumbnail.jpg"
    os.makedirs(os.path.dirname(os.path.abspath(out_cover)), exist_ok=True)

    prompt, negative_prompt = build_artwork_prompt(style, title, category, description, seed)

    result = {
        "cover": out_cover,
        "thumbnail": out_thumbnail,
        "provider": "none",
        "model": "none",
        "prompt": prompt[:200] + "..." if len(prompt) > 200 else prompt,
        "success": False,
        "error": None,
    }

    # --- Try Cloudflare ---
    cf_ok, cf_info = generate_cover_cloudflare(
        prompt, negative_prompt, out_cover,
        width=COVER_SIZE[0], height=COVER_SIZE[1], seed=seed
    )
    if cf_ok:
        result["provider"] = cf_info["provider"]
        result["model"] = cf_info["model"]
        result["success"] = True
    else:
        # Log the reason (never expose token values)
        safe_reason = str(cf_info).replace(
            os.environ.get("CLOUDFLARE_API_TOKEN", ""), "***"
        )
        print(f"[Artwork] Cloudflare unavailable ({safe_reason}). Using procedural fallback.")
        result["provider"] = "procedural_pillow"
        result["model"] = "pillow_landscape_v2"
        result["error"] = safe_reason

        ok = generate_cover_procedural(style, title, out_cover, seed=seed, size=COVER_SIZE)
        result["success"] = ok

    # --- Make thumbnail from cover (always uses Pillow) ---
    if result["success"] and os.path.isfile(out_cover):
        make_thumbnail(out_cover, out_thumbnail, title, style,
                       channel_name=channel_name)
        result["thumbnail"] = out_thumbnail

    return result
