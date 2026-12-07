"""Launcher: apply the sectioned .env to the process, then run the evaluation harness.

The protected ``baseline.py``/``evaluate.py`` read credentials from the process
environment. Running them directly therefore requires exporting values by hand.
This launcher reuses :func:`llm_client.load_settings` (which parses the duplicate
``MODEL_NAME`` sections correctly) to fill any absent variables from ``.env``
before importing the harness. Already-exported values always win.

Usage::

    python run_eval.py --output results/evaluation.json
"""
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from llm_client import load_settings  # noqa: E402

load_settings(apply_environ=True)

from evaluate import main  # noqa: E402


if __name__ == "__main__":
    main()
