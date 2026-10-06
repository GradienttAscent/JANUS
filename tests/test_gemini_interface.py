"""Unit tests for GeminiModelInterface backend."""
import os
from unittest.mock import MagicMock, patch
import pytest
from experiments.generation.run_generation import ModelConfig, ModelInterface
from experiments.generation.gemini_interface import (
    GeminiModelInterface,
    DEFAULT_MODEL_ID,
)
def test_gemini_interface_subclasses_model_interface():
    assert issubclass(GeminiModelInterface, ModelInterface)
def test_gemini_interface_missing_api_key():
    with patch.dict(os.environ, {}, clear=True):
        with pytest.raises(ValueError, match="Gemini API key not found"):
            GeminiModelInterface()
def test_gemini_interface_default_configuration():
    mock_client = MagicMock()
    with patch("experiments.generation.gemini_interface.genai.Client", return_value=mock_client):
        interface = GeminiModelInterface(api_key="fake-key-for-unit-test")
        assert interface.config.model_id == DEFAULT_MODEL_ID
        assert interface.config.provider == "google"
        assert interface.config.temperature == 0.0
        assert interface.config.top_p == 1.0
        assert interface.config.max_output_tokens == 2048
def test_gemini_interface_generate_call():
    mock_client = MagicMock()
    mock_response = MagicMock()
    mock_response.text = "```python\ndef answer():\n    return 1\n```"
    mock_client.models.generate_content.return_value = mock_response
    with patch("experiments.generation.gemini_interface.genai.Client", return_value=mock_client):
        interface = GeminiModelInterface(api_key="fake-key-for-unit-test")
        result = interface.generate(
            system_prompt="System instructions.",
            user_prompt="Write a function.",
        )
        assert result == "```python\ndef answer():\n    return 1\n```"
        mock_client.models.generate_content.assert_called_once()
        call_kwargs = mock_client.models.generate_content.call_args.kwargs
        assert call_kwargs["model"] == DEFAULT_MODEL_ID
        assert call_kwargs["contents"] == "Write a function."
        config = call_kwargs["config"]
        assert config.system_instruction == "System instructions."
        assert config.temperature == 0.0
        assert config.top_p == 1.0
        assert config.max_output_tokens == 2048
def test_gemini_interface_transient_retry_success():
    from experiments.generation.gemini_interface import DEFAULT_GEMINI_INTER_REQUEST_DELAY
    mock_client = MagicMock()
    mock_success = MagicMock()
    mock_success.text = "```python\npass\n```"
    # Fail once with 429 then succeed
    mock_client.models.generate_content.side_effect = [
        RuntimeError("429 RESOURCE_EXHAUSTED: retry in 0.1s"),
        mock_success,
    ]
    with patch("experiments.generation.gemini_interface.genai.Client", return_value=mock_client):
        with patch("experiments.generation.gemini_interface.time.sleep") as mock_sleep:
            interface = GeminiModelInterface(api_key="fake-key-for-unit-test")
            result = interface.generate(system_prompt="sys", user_prompt="user")
            assert result == "```python\npass\n```"
            assert mock_client.models.generate_content.call_count == 2
            mock_sleep.assert_called_once()
def test_gemini_interface_exhausted_retries_raises():
    mock_client = MagicMock()
    mock_client.models.generate_content.side_effect = RuntimeError("429 RESOURCE_EXHAUSTED")
    with patch("experiments.generation.gemini_interface.genai.Client", return_value=mock_client):
        with patch("experiments.generation.gemini_interface.time.sleep"):
            interface = GeminiModelInterface(api_key="fake-key-for-unit-test")
            with pytest.raises(RuntimeError, match="429 RESOURCE_EXHAUSTED"):
                interface.generate(system_prompt="sys", user_prompt="user")
            # 1 initial attempt + 3 retries = 4 calls total
            assert mock_client.models.generate_content.call_count == 4
def test_default_inter_request_delay_constant():
    from experiments.generation.gemini_interface import DEFAULT_GEMINI_INTER_REQUEST_DELAY
    # Must be at least 4.0s (15 RPM) and conservative (e.g. 5.0s)
    assert DEFAULT_GEMINI_INTER_REQUEST_DELAY >= 4.0
    assert DEFAULT_GEMINI_INTER_REQUEST_DELAY == 5.0
