"""V4 generation prompt construction.

Provides a single fixed template with clearly separated sections for task,
repository/target context, retrieved context, and output requirements.  The
rendered prompt never reveals the experiment condition, compatibility labels,
or filtering provenance to the generation model.
"""

from __future__ import annotations

import hashlib
from dataclasses import dataclass, field


# ---------------------------------------------------------------------------
# System prompt (identical across all conditions)
# ---------------------------------------------------------------------------

SYSTEM_PROMPT = (
    "You are a Python code-generation assistant.  You receive a coding task, "
    "the current state of the target file, and optionally some retrieved code "
    "examples from the project's history.  Write only the requested Python "
    "code.  Output the code inside a single ```python ... ``` fenced block.  "
    "Do not add explanations outside the code block."
)


# ---------------------------------------------------------------------------
# User prompt template
# ---------------------------------------------------------------------------

_USER_TEMPLATE = """\
## Task

{task_description}

## Target file context

The target file is `{target_file}` in repository `{repository}` \
(commit {target_commit}).

Current target definition:
```python
{target_signature}
```

## Retrieved code examples

{retrieved_context_block}

## Output requirements

Write a Python function or code snippet that satisfies the task above.
Use only APIs consistent with the target file context shown.
Return your answer inside a single ```python ... ``` fenced code block.
"""

_NO_CONTEXT_BLOCK = "No retrieved examples are available for this task."

_CONTEXT_ITEM_TEMPLATE = """\
### Example {index}
```python
{snippet}
```
"""


# ---------------------------------------------------------------------------
# Dataclasses
# ---------------------------------------------------------------------------

@dataclass(frozen=True)
class ContextItem:
    """One retrieved code chunk presented to the model."""

    context_id: str
    snippet: str
    rank: int
    source_commit: str


@dataclass(frozen=True)
class RenderedPrompt:
    """An immutable rendered prompt ready for model submission."""

    system_prompt: str
    user_prompt: str
    prompt_hash: str
    task_id: str
    condition: str
    context_ids: list[str] = field(default_factory=list)

    def to_dict(self) -> dict:
        return {
            "system_prompt": self.system_prompt,
            "user_prompt": self.user_prompt,
            "prompt_hash": self.prompt_hash,
            "task_id": self.task_id,
            "condition": self.condition,
            "context_ids": list(self.context_ids),
        }


# ---------------------------------------------------------------------------
# Rendering
# ---------------------------------------------------------------------------

def _build_context_block(context_items: list[ContextItem]) -> str:
    if not context_items:
        return _NO_CONTEXT_BLOCK
    parts: list[str] = []
    for i, item in enumerate(context_items, 1):
        parts.append(
            _CONTEXT_ITEM_TEMPLATE.format(index=i, snippet=item.snippet)
        )
    return "\n".join(parts)


def render_prompt(
    *,
    task_id: str,
    task_description: str,
    repository: str,
    target_file: str,
    target_commit: str,
    target_signature: str,
    condition: str,
    context_items: list[ContextItem] | None = None,
) -> RenderedPrompt:
    """Render the fixed prompt template for a single generation request.

    Parameters
    ----------
    task_id:
        Unique identifier for this benchmark task.
    task_description:
        Natural-language description of the coding task.
    repository:
        Repository name / identifier.
    target_file:
        File path within the repository.
    target_commit:
        SHA of the target repository state.
    target_signature:
        Current-state target definition (signature / source).
    condition:
        Experiment condition name (NO_CONTEXT, RAW, STATIC_ONLY, JANUS).
    context_items:
        Retrieved context items to include.  ``None`` or ``[]`` for the
        NO_CONTEXT condition.

    Returns
    -------
    RenderedPrompt
        Immutable prompt record with a SHA-256 content hash.
    """
    items = context_items or []
    context_block = _build_context_block(items)
    user_prompt = _USER_TEMPLATE.format(
        task_description=task_description,
        target_file=target_file,
        repository=repository,
        target_commit=target_commit,
        target_signature=target_signature,
        retrieved_context_block=context_block,
    )
    combined = SYSTEM_PROMPT + "\n" + user_prompt
    prompt_hash = hashlib.sha256(combined.encode()).hexdigest()
    return RenderedPrompt(
        system_prompt=SYSTEM_PROMPT,
        user_prompt=user_prompt,
        prompt_hash=prompt_hash,
        task_id=task_id,
        condition=condition,
        context_ids=[item.context_id for item in items],
    )
