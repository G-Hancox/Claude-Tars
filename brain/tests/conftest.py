import os

# The tests never talk to a real Ollama: the local mind is off unless a test switches it on.
os.environ["TARS_LOCAL_BRAIN"] = "0"
