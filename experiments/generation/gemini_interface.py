"""Google Gemini model backend for V4 generation experiments.

Uses the official google-genai SDK to interact with the Google Gemini API.
Adheres strictly to the ModelInterface contract defined in run_generation.py.
"""

from __future__ import annotations

import os
import re
import sys
import time
from pathlib import Path
from typing import Any

from google import genai
from google.genai import types

from experiments.generation.run_generation import ModelConfig, ModelInterface

# Attempt to load .env from project root or user home if python-dotenv is installed
try:
    from dotenv import load_dotenv
    load_dotenv()
    load_dotenv(Path.home() / ".env")
except ImportError:
    pass

DEFAULT_MODEL_ID = "gemini-3.5-flash-lite"
# Conservative inter-request delay (5.0s => max 12 requests/minute, well below the 15 RPM limit)
DEFAULT_GEMINI_INTER_REQUEST_DELAY = 5.0


class GeminiModelInterface(ModelInterface):
    """Google Gemini backend conforming to the ModelInterface contract."""

    def __init__(
        self,
        config: ModelConfig | None = None,
        api_key: str | None = None,
    ):
        if config is None:
            config = ModelConfig(
                model_id=DEFAULT_MODEL_ID,
                provider="google",
                temperature=0.0,
                top_p=1.0,
                max_output_tokens=2048,
                context_token_budget=4096,
            )
        super().__init__(config)

        # Read API key strictly from parameter or environment variables
        # Never log or expose the key value
        resolved_key = (
            api_key
            or os.environ.get("GEMINI_API_KEY")
            or os.environ.get("GOOGLE_API_KEY")
        )
        if not resolved_key:
            raise ValueError(
                "Gemini API key not found. Please set GEMINI_API_KEY or GOOGLE_API_KEY in the environment."
            )

        self._client = genai.Client(api_key=resolved_key)

    def generate(self, system_prompt: str, user_prompt: str) -> str:
        """Generate completion using the official google-genai SDK.

        Passes system_instruction, temperature, top_p, max_output_tokens,
        and seed (if configured) via types.GenerateContentConfig.
        Handles transient 429 / 503 errors with backoff while reporting
        genuine API failures clearly.
        """
        config = types.GenerateContentConfig(
            system_instruction=system_prompt if system_prompt else None,
            temperature=self.config.temperature,
            top_p=self.config.top_p,
            max_output_tokens=self.config.max_output_tokens,
            seed=self.config.seed,
        )

        max_retries = 3
        for attempt in range(max_retries + 1):
            try:
                response = self._client.models.generate_content(
                    model=self.config.model_id,
                    contents=user_prompt,
                    config=config,
                )
                return response.text if response.text is not None else ""
            except Exception as exc:
                err_msg = str(exc)
                is_rate_limit = "429" in err_msg or "RESOURCE_EXHAUSTED" in err_msg
                is_unavailable = "503" in err_msg or "UNAVAILABLE" in err_msg
                if (is_rate_limit or is_unavailable) and attempt < max_retries:
                    retry_delay = 5.0 * (2 ** attempt)
                    if is_rate_limit:
                        match = re.search(r"retry in ([\d\.]+)s", err_msg, re.IGNORECASE)
                        if match:
                            retry_delay = max(retry_delay, float(match.group(1)) + 1.0)
                        else:
                            retry_delay = max(retry_delay, 30.0)
                    print(
                        f"Transient Gemini API error ({exc.__class__.__name__}) on attempt {attempt + 1}/{max_retries + 1}. "
                        f"Retrying in {retry_delay:.1f}s...",
                        file=sys.stderr,
                    )
                    time.sleep(retry_delay)
                else:
                    print(
                        f"GENUINE GEMINI API FAILURE after {attempt + 1} attempt(s): {exc}",
                        file=sys.stderr,
                    )
                    raise
