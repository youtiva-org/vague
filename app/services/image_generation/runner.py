"""image_generation service — OpenAI gpt-image-1 (with dall-e-3 fallback).

Saves the PNG to {UPLOAD_FOLDER_PATH}/generated/<uuid>.png and returns
metadata.image_url that the frontend can render in an <img> tag.
"""
from __future__ import annotations

import base64
import logging
import os
import uuid
from typing import Any, Dict

from openai import AsyncOpenAI

from app.config.settings import settings
from app.services.types import ServiceContext, ServiceResult

logger = logging.getLogger(__name__)

VALID_SIZES = {"1024x1024", "1024x1536", "1536x1024", "auto"}
GENERATED_SUBDIR = "generated"


def _generated_dir() -> str:
    base = settings.UPLOAD_FOLDER_PATH or "./uploads"
    path = os.path.join(base, GENERATED_SUBDIR)
    os.makedirs(path, exist_ok=True)
    return path


async def run(ctx: ServiceContext, args: Dict[str, Any]) -> ServiceResult:
    prompt = (args.get("prompt") or args.get("description") or "").strip()
    if not prompt:
        return ServiceResult(success=False, error="No prompt provided")
    if not settings.OPENAI_API_KEY:
        return ServiceResult(success=False, error="OPENAI_API_KEY not configured")

    size = args.get("size") or "1024x1024"
    if size not in VALID_SIZES:
        size = "1024x1024"
    quality = args.get("quality") or "standard"

    client = AsyncOpenAI(api_key=settings.OPENAI_API_KEY)
    model = settings.IMAGE_MODEL or "gpt-image-1"

    image_b64 = None
    image_url_remote = None
    used_model = model
    try:
        resp = await client.images.generate(
            model=model,
            prompt=prompt,
            size=size,
            n=1,
        )
        item = resp.data[0]
        image_b64 = getattr(item, "b64_json", None)
        image_url_remote = getattr(item, "url", None)
    except Exception as e:
        logger.warning("primary image model %s failed: %s; trying dall-e-3", model, e)
        try:
            resp = await client.images.generate(
                model="dall-e-3",
                prompt=prompt,
                size="1024x1024" if size not in {"1024x1024", "1792x1024", "1024x1792"} else size,
                n=1,
                quality=quality,
                response_format="b64_json",
            )
            used_model = "dall-e-3"
            item = resp.data[0]
            image_b64 = getattr(item, "b64_json", None)
            image_url_remote = getattr(item, "url", None)
        except Exception as e2:
            return ServiceResult(success=False, error=f"image generation failed: {e2}")

    image_url_local = None
    if image_b64:
        try:
            png_bytes = base64.b64decode(image_b64)
            fname = f"img_{uuid.uuid4().hex[:10]}.png"
            fpath = os.path.join(_generated_dir(), fname)
            with open(fpath, "wb") as fh:
                fh.write(png_bytes)
            image_url_local = f"/generated/{fname}"
        except Exception as e:
            logger.warning("failed to persist generated image: %s", e)

    image_url = image_url_local or image_url_remote
    if not image_url:
        return ServiceResult(success=False, error="image was generated but no URL is available")

    return ServiceResult(
        success=True,
        content=(
            f"An image was generated for the prompt: {prompt!r}.\n"
            f"It is available at {image_url}. Describe it briefly to the user."
        ),
        metadata={
            "image_url": image_url,
            "prompt": prompt,
            "size": size,
            "model": used_model,
        },
    )
