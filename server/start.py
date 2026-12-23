"""Start llama-server + cloudflared. Prints ENDPOINT and API_KEY."""
import os, re, sys, time, subprocess
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent))
import config as C


def sh(cmd):
    print(f"$ {cmd}", flush=True)
    subprocess.run(cmd, shell=True, check=True)


def main():
    quant_path = f"{C.CACHE_DIR}/{C.MODEL_TAG}.gguf"
    if not os.path.exists(quant_path):
        sys.exit(f"model missing: {quant_path}\n  run setup.py first "
                 f"(check HOUND_MODEL matches: {C.MODEL_CHOICE})")

    subprocess.run("pkill -f 'llama-server.*-m' 2>/dev/null || true", shell=True)
    subprocess.run("pkill -f cloudflared 2>/dev/null || true", shell=True)
    time.sleep(1)
    os.makedirs(C.LOG_DIR, exist_ok=True)

    llog = open(f"{C.LOG_DIR}/llama.log", "w")
    subprocess.Popen(
        [f"{C.LLAMA_DIR}/build/bin/llama-server",
         "-m", quant_path,
         "--host", "127.0.0.1", "--port", str(C.PORT),
         "-c", str(C.CTX), "-ngl", str(C.NGL), "--jinja",
         "--api-key", C.API_KEY],
        stdout=llog, stderr=subprocess.STDOUT,
    )

    for i in range(60):
        time.sleep(2)
        r = subprocess.run(
            f"curl -s -o /dev/null -w '%{{http_code}}' http://127.0.0.1:{C.PORT}/health",
            shell=True, capture_output=True, text=True,
        )
        if r.stdout.strip() == "200":
            print("[+] llama-server healthy")
            break
        if i == 59:
            print(open(f"{C.LOG_DIR}/llama.log").read()[-3000:])
            sys.exit("llama-server did not come up")

    if not os.path.exists("/usr/local/bin/cloudflared"):
        sh("wget -q https://github.com/cloudflare/cloudflared/releases/latest/download/cloudflared-linux-amd64 -O /usr/local/bin/cloudflared")
        sh("chmod +x /usr/local/bin/cloudflared")

    tlog_path = f"{C.LOG_DIR}/tunnel.log"
    subprocess.Popen(
        ["cloudflared", "tunnel", "--url", f"http://127.0.0.1:{C.PORT}", "--no-autoupdate"],
        stdout=open(tlog_path, "w"), stderr=subprocess.STDOUT,
    )

    url = None
    for _ in range(30):
        time.sleep(2)
        m = re.search(r"https://[a-z0-9-]+\.trycloudflare\.com", open(tlog_path).read())
        if m:
            url = m.group(0); break
    if not url:
        print(open(tlog_path).read()[-2000:])
        sys.exit("cloudflared tunnel failed")

    print("\n" + "=" * 62)
    print(f"  MODEL={C.MODEL_CHOICE}  ({C.MODEL_TAG})")
    print(f"  ENDPOINT={url}/v1/chat/completions")
    print(f"  API_KEY={C.API_KEY}")
    print("=" * 62)
    print(f"\nLogs: {C.LOG_DIR}/llama.log   {C.LOG_DIR}/tunnel.log")
    print("Next (on Kali):  python3 configure.py")


if __name__ == "__main__":
    main()
