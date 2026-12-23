"""Colab server config — model toggle + constants."""
import os

MODELS = {
    "7b": {
        "repo": "huihui-ai/Qwen2.5-7B-Instruct-abliterated",
        "tag":  "qwen25-7b-abliterated-Q4_K_M",
    },
    "14b": {
        "repo": "huihui-ai/Qwen2.5-14B-Instruct-abliterated",
        "tag":  "qwen25-14b-abliterated-Q4_K_M",
    },
}

MODEL_CHOICE = os.environ.get("HOUND_MODEL", "7b").lower()
if MODEL_CHOICE not in MODELS:
    raise SystemExit(f"HOUND_MODEL must be '7b' or '14b', got {MODEL_CHOICE!r}")

MODEL_REPO = MODELS[MODEL_CHOICE]["repo"]
MODEL_TAG  = MODELS[MODEL_CHOICE]["tag"]

LLAMA_DIR  = "/content/llama.cpp"
WORK_DIR   = "/content/work"

# Use Drive cache only if Drive is already mounted (from notebook cell).
# Never call drive.mount() from inside a !python subprocess — crashes IPython.
DRIVE_ROOT = "/content/drive/MyDrive/hounded-ai"
if os.path.isdir("/content/drive/MyDrive"):
    CACHE_DIR = f"{DRIVE_ROOT}/models"
else:
    CACHE_DIR = "/content/models"

LOG_DIR = "/content/hounded-logs"

API_KEY = os.environ.get("HOUND_API_KEY", "hounded-ai")

PORT = 8080
CTX  = 8192
NGL  = 99
