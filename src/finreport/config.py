"""All settings, from the environment or `.env`."""

import os
from pathlib import Path

from dotenv import load_dotenv

load_dotenv()

ROOT = Path(__file__).resolve().parents[2]
DATA = Path(os.getenv("DATA_DIR") or ROOT / "data")  # downloaded: questions and reports
CACHE = Path(os.getenv("CACHE_DIR") or ROOT / ".cache")  # made here: parsed pages, vectors, search models

# The published questions and reports, at one fixed commit.
SOURCE = "https://raw.githubusercontent.com/patronus-ai/financebench/cc39aeb4afdf33909ee1412188bf89035950c2eb"

LOCAL_MODEL = "qwen3.5:4b-16k"  # made from Modelfile
LLM_PROVIDER = os.getenv("LLM_PROVIDER") or "ollama"  # ollama | openai (and everything compatible) | anthropic
LLM_MODEL = os.getenv("LLM_MODEL") or {"ollama": LOCAL_MODEL, "anthropic": "claude-opus-5-6"}.get(LLM_PROVIDER, "")
OPENAI_BASE_URL = os.getenv("OPENAI_BASE_URL") or ""

FIGURES = os.getenv("FIGURES") == "1"  # let the model describe pages with charts; it must be able to see

THREADS = int(os.getenv("THREADS") or 0) or None  # None: all cores
PIECE_CHARS = 1400  # size of a text piece, and of every piece in the methods that ignore tables
OVERLAP_CHARS = 250
CONTEXT_CHARS = int(os.getenv("CONTEXT_CHARS") or 14_000)  # what the model gets to read per question, for every method
