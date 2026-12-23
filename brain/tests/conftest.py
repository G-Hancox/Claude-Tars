import os

# The tests never talk to a real Ollama: the local mind is off unless a test switches it on.
os.environ["TARS_LOCAL_BRAIN"] = "0"
os.environ["TARS_RERANK"] = "0"             # no reranker download in tests

import tempfile  # noqa: E402

# Training examples from tests go in a throwaway folder, never the real one.
os.environ["TARS_TRAINING_DIR"] = tempfile.mkdtemp()
os.environ["TARS_HEARING_FILE"] = os.path.join(tempfile.mkdtemp(), "hearing.json")
os.environ["TARS_GAMING_FILE"] = os.path.join(tempfile.mkdtemp(), "gaming.json")
os.environ["TARS_USAGE_FILE"] = os.path.join(tempfile.mkdtemp(), "usage.json")
os.environ["TARS_PEOPLE_FILE"] = os.path.join(tempfile.mkdtemp(), "people.json")
os.environ["TARS_HEARING_CORRECTIONS"] = os.path.join(tempfile.mkdtemp(), "hearing-corrections.jsonl")
