import os

# The tests never talk to a real Ollama: the local mind is off unless a test switches it on.
os.environ["TARS_LOCAL_BRAIN"] = "0"
os.environ["TARS_RERANK"] = "0"             # no reranker download in tests

import tempfile  # noqa: E402

os.environ["TARS_OLLAMA_START"] = "0"       # tests never start the real Ollama
os.environ["TARS_OLLAMA_FILE"] = os.path.join(tempfile.mkdtemp(), "ollama.json")

# Training examples from tests go in a throwaway folder, never the real one.
os.environ["TARS_TRAINING_DIR"] = tempfile.mkdtemp()
os.environ["TARS_HEARING_FILE"] = os.path.join(tempfile.mkdtemp(), "hearing.json")
os.environ["TARS_GAMING_FILE"] = os.path.join(tempfile.mkdtemp(), "gaming.json")
os.environ["TARS_USAGE_FILE"] = os.path.join(tempfile.mkdtemp(), "usage.json")
os.environ["TARS_INNER_FOLDER"] = tempfile.mkdtemp()
os.environ["TARS_PEOPLE_FILE"] = os.path.join(tempfile.mkdtemp(), "people.json")
os.environ["TARS_HEARING_CORRECTIONS"] = os.path.join(tempfile.mkdtemp(), "hearing-corrections.jsonl")

# The tests run on the same PC as the real robots: use other ports, so a test can never tell a
# live brain to quit or post in its chat (it happened, Dec 28).
import sys  # noqa: E402

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import tars_robot  # noqa: E402
import tars_control  # noqa: E402

for _r in tars_robot.ROBOTS.values():
    _r["lock_port"] += 5000
    _r["chat_port"] += 5000
tars_robot.LOCK_PORT += 5000
tars_robot.CHAT_PORT += 5000
tars_control.CONTROL_PORT += 5000
