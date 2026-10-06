"""Minimal connectivity and configuration test for GeminiModelInterface.

IMPORTANT:
This is strictly a CONNECTIVITY TEST, NOT an experiment generation.
It makes at most one minimal test call ("ping/pong") to verify API authentication
and connectivity without modifying any benchmark data or running experiment tasks.
"""

from __future__ import annotations

import os
import sys
from pathlib import Path

# Add repo root to path
_ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(_ROOT))

from experiments.generation.run_generation import ModelConfig, ModelInterface
from experiments.generation.gemini_interface import GeminiModelInterface, DEFAULT_MODEL_ID


def run_connectivity_test():
    print("=" * 70)
    print("  GEMINI BACKEND CONNECTIVITY TEST (NOT AN EXPERIMENT GENERATION)")
    print("=" * 70)

    # 1. Interface conformance check
    print("\n[1/3] Checking ModelInterface conformance...")
    assert issubclass(GeminiModelInterface, ModelInterface), "Must inherit from ModelInterface"
    print("  -> GeminiModelInterface correctly subclasses ModelInterface.")

    # 2. Configuration verification
    print("\n[2/3] Verifying default configuration...")
    config = ModelConfig(
        model_id=DEFAULT_MODEL_ID,
        provider="google",
        temperature=0.0,
        top_p=1.0,
        max_output_tokens=2048,
        context_token_budget=4096,
    )
    print(f"  -> Model ID:              {config.model_id}")
    print(f"  -> Provider:              {config.provider}")
    print(f"  -> Temperature:           {config.temperature}")
    print(f"  -> Top-p:                 {config.top_p}")
    print(f"  -> Max Output Tokens:     {config.max_output_tokens}")
    print(f"  -> Context Token Budget:  {config.context_token_budget}")

    # 3. Environment & API connectivity
    print("\n[3/3] Checking API key & performing single connectivity request...")
    has_key = bool(os.environ.get("GEMINI_API_KEY") or os.environ.get("GOOGLE_API_KEY"))
    if not has_key:
        print("  -> WARNING: No GEMINI_API_KEY or GOOGLE_API_KEY found in environment.")
        print("  -> Remote API round-trip cannot proceed without an API key.")
        return False

    print("  -> API key detected in environment (value hidden).")
    try:
        interface = GeminiModelInterface(config=config)
        print("  -> Initialized GeminiModelInterface successfully.")
        print("  -> Sending single test ping request to Gemini API...")
        response = interface.generate(
            system_prompt="You are an automated connectivity verification test.",
            user_prompt="Respond with 'PONG' only.",
        )
        print(f"  -> Response received: {response.strip()!r}")
        print("\n" + "=" * 70)
        print("  CONNECTIVITY TEST PASSED SUCCESSFULLY.")
        print("=" * 70)
        return True
    except Exception as e:
        print(f"  -> ERROR during API call: {e}")
        print("\n" + "=" * 70)
        print("  CONNECTIVITY TEST FAILED.")
        print("=" * 70)
        return False


if __name__ == "__main__":
    success = run_connectivity_test()
    sys.exit(0 if success else 1)
