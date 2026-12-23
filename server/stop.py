"""Kill llama-server + cloudflared."""
import subprocess
subprocess.run("pkill -f 'llama-server.*-m' 2>/dev/null || true", shell=True)
subprocess.run("pkill -f cloudflared 2>/dev/null || true", shell=True)
print("[+] stopped")
