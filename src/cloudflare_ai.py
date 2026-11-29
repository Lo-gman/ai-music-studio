"""
AI Music Studio - Cloudflare Workers AI Image Client.
Generates artwork via Cloudflare Workers AI (text-to-image).
Falls back gracefully when credentials are missing or rate-limited.
"""

import os
import json
import logging
import time
import base64
from typing import Optional
from urllib.request import Request, urlopen
from urllib.error import URLError, HTTPError

logger = logging.getLogger(__name__)

# Cloudflare Workers AI endpoints
CF_API_BASE = "https://api.cloudflare.com/client/v4"

# Models that support text-to-image on Workers AI
# Stable Diffusion XL Lightning is fast, free-tier friendly, and suitable for
# atmospheric/landscape artwork.
# Verify availability at https://developers.cloudflare.com/workers-ai/models/
MODEL_ID = "@cf/lykon/dreamshaper-8-lcm"


class CloudflareAIError(Exception):
    """Raised when Cloudflare AI API fails after retries."""


class CloudflareAIClient:
    """Client for Cloudflare Workers AI image generation."""

    def __init__(
        self,
        account_id: Optional[str] = None,
        api_token: Optional[str] = None,
        model_id: str = MODEL_ID,
        max_retries: int = 2,
        timeout: int = 60,
    ):
        self.account_id = account_id or os.environ.get("CLOUDFLARE_ACCOUNT_ID", "")
        self.api_token = api_token or os.environ.get("CLOUDFLARE_API_TOKEN", "")
        self.model_id = model_id
        self.max_retries = max_retries
        self.timeout = timeout
        self._available = bool(self.account_id and self.api_token)

    @property
    def available(self) -> bool:
        """True if credentials are configured."""
        return self._available

    def generate_image(
        self,
        prompt: str,
        width: int = 1024,
        height: int = 1024,
        num_steps: int = 4,   # LCM models converge fast
        guidance: float = 1.0,
    ) -> bytes:
        """Generate an image from text prompt. Returns raw PNG bytes."""
        if not self._available:
            raise CloudflareAIError("Cloudflare credentials not configured")

        url = f"{CF_API_BASE}/{self.account_id}/ai/run/{self.model_id}"
        headers = {
            "Authorization": f"Bearer {self.api_token}",
            "Content-Type": "application/json",
        }
        payload = {
            "prompt": prompt,
            "width": width,
            "height": height,
            "num_steps": num_steps,
            "guidance": guidance,
        }

        last_error: Optional[Exception] = None
        for attempt in range(self.max_retries):
            try:
                req = Request(url, data=json.dumps(payload).encode(), headers=headers)
                with urlopen(req, timeout=self.timeout) as resp:
                    if resp.status != 200:
                        raise CloudflareAIError(
                            f"Cloudflare API returned HTTP {resp.status}"
                        )
                    body = resp.read()
                    # Some deployments return JSON, others raw image bytes
                    try:
                        parsed = json.loads(body)
                        if isinstance(parsed, dict) and parsed.get("result", {}).get("image"):
                            # base64-encoded image
                            return base64.b64decode(parsed["result"]["image"])
                        if isinstance(parsed, dict) and parsed.get("success") is False:
                            raise CloudflareAIError(
                                f"Cloudflare API error: {parsed.get('errors', [{}])[0].get('message', 'unknown')}"
                            )
                    except (json.JSONDecodeError, AttributeError):
                        # Assume raw image bytes
                        return body
                    return body
            except HTTPError as e:
                last_error = CloudflareAIError(f"HTTP {e.code}: {e.read().decode(errors='ignore')[:200]}")
                if e.code in (401, 403):
                    logger.error("Cloudflare API auth failed - check credentials")
                    break
                if e.code == 429:
                    logger.warning("Cloudflare rate limit hit, backing off")
                    time.sleep(2 ** attempt)
                    continue
            except URLError as e:
                last_error = CloudflareAIError(f"Network error: {e}")
                time.sleep(1)
            except Exception as e:
                last_error = CloudflareAIError(str(e))
                break

        raise last_error or CloudflareAIError("Unknown Cloudflare AI error")
