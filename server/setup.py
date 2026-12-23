"""Colab setup — idempotent. First run ~30 min, cached ~2 min."""
import os, sys, subprocess, shutil
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent))
import config as C


def sh(cmd):
    print(f"$ {cmd}", flush=True)
    r = subprocess.run(cmd, shell=True)
    if r.returncode != 0:
        sys.exit(f"FAILED: {cmd}")


def main():
    print(f"[*] model: {C.MODEL_CHOICE} ({C.MODEL_REPO})")
    print(f"[*] cache dir: {C.CACHE_DIR}")

    for d in (C.WORK_DIR, C.CACHE_DIR, C.LOG_DIR):
        os.makedirs(d, exist_ok=True)

    sh("apt-get update -qq && apt-get install -y -qq build-essential cmake git")

    build_marker = f"{C.LLAMA_DIR}/build/bin/llama-server"
    if not os.path.exists(build_marker):
        if not os.path.isdir(C.LLAMA_DIR):
            sh(f"git clone --depth 1 https://github.com/ggerganov/llama.cpp {C.LLAMA_DIR}")
        sh(f"cmake -S {C.LLAMA_DIR} -B {C.LLAMA_DIR}/build -DGGML_CUDA=ON")
        sh(f"cmake --build {C.LLAMA_DIR}/build -j$(nproc)")
    else:
        print("[+] llama.cpp already built")

    quant_path = f"{C.CACHE_DIR}/{C.MODEL_TAG}.gguf"
    if os.path.exists(quant_path):
        print(f"[+] model cached: {quant_path}")
        print("[+] setup complete")
        return

    print(f"[+] downloading {C.MODEL_REPO}")
    sh("pip install -q huggingface_hub gguf sentencepiece protobuf")
    sh(f"if [ -f {C.LLAMA_DIR}/requirements/requirements-convert_hf_to_gguf.txt ]; then "
       f"pip install -q -r {C.LLAMA_DIR}/requirements/requirements-convert_hf_to_gguf.txt; "
       f"elif [ -f {C.LLAMA_DIR}/requirements.txt ]; then "
       f"pip install -q -r {C.LLAMA_DIR}/requirements.txt; fi")

    sh(f"python -c \"from huggingface_hub import snapshot_download; "
       f"snapshot_download('{C.MODEL_REPO}', local_dir='{C.WORK_DIR}/model')\"")

    print("[+] converting to f16 gguf")
    f16 = f"{C.WORK_DIR}/model-f16.gguf"
    sh(f"python {C.LLAMA_DIR}/convert_hf_to_gguf.py {C.WORK_DIR}/model --outfile {f16}")

    print(f"[+] quantizing -> {quant_path}")
    sh(f"{C.LLAMA_DIR}/build/bin/llama-quantize {f16} {quant_path} Q4_K_M")

    shutil.rmtree(f"{C.WORK_DIR}/model", ignore_errors=True)
    if os.path.exists(f16):
        os.remove(f16)

    print("[+] setup complete")


if __name__ == "__main__":
    main()
