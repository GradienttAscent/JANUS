import json
from pathlib import Path
import sys

_ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(_ROOT))

from experiments.generation.run_generation import (
    GenerationTask, run_generation, VALID_CONDITIONS
)
from experiments.generation.gemini_interface import (
    GeminiModelInterface, DEFAULT_GEMINI_INTER_REQUEST_DELAY
)
from janus.generation.prompts import ContextItem
from janus.generation.evaluator import compute_condition_metrics, evaluate_generation, ExecutionOutcome

# Target cases
TARGET_CASES = {
    'werkzeug-fe899d0cdf76-09449ee77934-src-werkzeug-sansio-multipart-py-multipartdecoder-01': {
        'task_description': "Write a function `create_decoder(content_boundary, size_limit, part_limit)` that instantiates and returns a `MultipartDecoder` configured with these limits.",
        'test_code': "_run_test('test_create', lambda: exec('decoder = create_decoder(\"bound\", 100, 10)\\nassert decoder.boundary == \"bound\"\\nassert decoder.max_parts == 10', globals()))\n",
        'target_signature': "class MultipartDecoder:\n    def __init__(self, boundary, max_form_memory_size=None, *, max_parts=None):\n        self.boundary = boundary\n        self.max_parts = max_parts\n",
        'mock_response': "```python\ndef create_decoder(content_boundary, size_limit, part_limit):\n    return MultipartDecoder(content_boundary, max_form_memory_size=size_limit, max_parts=part_limit)\n```"
    },
    'flask-b9013ede2213-4532e89efe9e-flask-cli-py-dispatchingapp-01': {
        'task_description': "Write a function `setup_app(loader_func, enable_eager, debug_mode=False)` that returns a `DispatchingApp`. Do not pass the debug flag if the application class does not support it.",
        'test_code': "_run_test('test_setup', lambda: exec('app = setup_app(\"load\", True)\\nassert app.loader == \"load\"\\nassert app.use_eager_loading == True', globals()))\n",
        'target_signature': "class DispatchingApp:\n    def __init__(self, loader, use_eager_loading=False):\n        self.loader = loader\n        self.use_eager_loading = use_eager_loading\n",
        'mock_response': "```python\ndef setup_app(loader_func, enable_eager, debug_mode=False):\n    return DispatchingApp(loader=loader_func, use_eager_loading=enable_eager)\n```"
    },
    'jinja-148a19138c19-60293416db69-src-jinja2-utils-py-pformat-01': {
        'task_description': "Write a function `format_value(obj_to_format, detailed=False)` that returns a formatted string using `pformat`. Pass detailed output flags only if the formatting function explicitly accepts them.",
        'test_code': "_run_test('test_format', lambda: exec('res = format_value(\"val\")\\nassert res == \"formatted_val\"', globals()))\n",
        'target_signature': "def pformat(obj):\n    return f'formatted_{obj}'\n",
        'mock_response': "```python\ndef format_value(obj_to_format, detailed=False):\n    return pformat(obj_to_format)\n```"
    },
    'click-607f015ad5b4-f41b71ccd765-click-exceptions-py-badoptionusage-03': {
        'task_description': "Instantiate and return a `BadOptionUsage` exception given a specific command-line option string and an error text string in a function `create_exception(option_str, error_str)`.",
        'test_code': "_run_test('test_exc', lambda: exec('exc = create_exception(\"--opt\", \"err\")\\nassert exc.option_name == \"--opt\"\\nassert exc.message == \"err\"', globals()))\n",
        'target_signature': "class BadOptionUsage(Exception):\n    def __init__(self, option_name, message, ctx=None):\n        self.option_name = option_name\n        self.message = message\n",
        'mock_response': "```python\ndef create_exception(option_str, error_str):\n    return BadOptionUsage(option_name=option_str, message=error_str)\n```"
    },
    'werkzeug-9fd03aa9679f-5bd20c3121b0-werkzeug-urls-py-url-quote-08': {
        'task_description': "Write a function `encode(string, unquoted, format)` that URL-encodes a string using `url_quote`. You must specify a set of unquoted/allowed characters and define the string's character format.",
        'test_code': "_run_test('test_encode', lambda: exec('res = encode(\"str\", \"!\", \"utf-8\")\\nassert res == \"str!utf-8\"', globals()))\n",
        'target_signature': "def url_quote(string, safe='/', charset='utf-8', errors='strict'):\n    return f'{string}{safe}{charset}'\n",
        'mock_response': "```python\ndef encode(string, unquoted, format):\n    return url_quote(string, safe=unquoted, charset=format)\n```"
    }
}

def main():
    print("Building tasks...")
    retrieval_data = json.load(open('results/retrieval/retrieval_results.json'))
    bm25 = retrieval_data['bm25_runs']['10']

    tasks = []
    for q in bm25:
        case_id = q['case_id']
        if case_id in TARGET_CASES:
            info = TARGET_CASES[case_id]
            task = GenerationTask(
                task_id=case_id,
                task_description=info['task_description'],
                repository="repo",
                target_file="target.py",
                target_commit="target-sha",
                target_signature=info['target_signature'],
                test_code=info['target_signature'] + "\n" + info['test_code'],
            )

            slots = q.get('retrieved_slots', [])

            # Build condition contexts
            task.condition_contexts['NO_CONTEXT'] = []

            task.condition_contexts['RAW'] = [
                ContextItem(
                    context_id=s['chunk_id'],
                    snippet=s.get('historical_source', ''),
                    rank=s['rank'],
                    source_commit='hist-sha'
                ) for s in slots if s.get('filter_verdicts', {}).get('raw')
            ]

            task.condition_contexts['STATIC_ONLY'] = [
                ContextItem(
                    context_id=s['chunk_id'],
                    snippet=s.get('historical_source', ''),
                    rank=s['rank'],
                    source_commit='hist-sha'
                ) for s in slots if s.get('filter_verdicts', {}).get('static_only')
            ]

            task.condition_contexts['JANUS'] = [
                ContextItem(
                    context_id=s['chunk_id'],
                    snippet=s.get('historical_source', ''),
                    rank=s['rank'],
                    source_commit='hist-sha'
                ) for s in slots if s.get('compatibility_status') == 'compatible'
            ]

            task.condition_contexts['INCOMPATIBLE_ONLY'] = [
                ContextItem(
                    context_id=s['chunk_id'],
                    snippet=s.get('historical_source', ''),
                    rank=s['rank'],
                    source_commit='hist-sha'
                ) for s in slots if s.get('compatibility_status') == 'incompatible'
            ]

            tasks.append(task)

    print(f"Built {len(tasks)} tasks. Starting runner...")

    model = GeminiModelInterface()

    conditions = ["NO_CONTEXT", "RAW", "STATIC_ONLY", "JANUS", "INCOMPATIBLE_ONLY"]
    records, manifest = run_generation(
        tasks=tasks,
        model=model,
        conditions=conditions,
        samples_per_condition=1,
        output_file="v4_gemini_generations.jsonl",
        inter_request_delay_seconds=DEFAULT_GEMINI_INTER_REQUEST_DELAY,
        resume=True,
    )

    print("\nRunning evaluation on generated records...")
    results = []
    for r in records:
        # Find corresponding task
        task = next(t for t in tasks if t.task_id == r.task_id)
        res = evaluate_generation(
            task_id=r.task_id,
            model=r.model,
            condition=r.condition,
            sample_id=r.sample_id,
            model_output=r.generated_output,
            test_code=task.test_code
        )
        results.append(res)

    metrics = compute_condition_metrics(results)
    print("\n--- Pipeline Validation Metrics ---")
    for cond in conditions:
        m = metrics[cond]
        print(f"[{cond}] PASS@1: {m.pass_rate:.2f} ({m.pass_count}/{m.total_tasks}) - Syntax: {m.syntax_success_rate:.2f}")

if __name__ == "__main__":
    main()
