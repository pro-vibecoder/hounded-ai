#!/usr/bin/env python3
"""configure.py — interactive setup wizard. Writes agent.env."""
import json, sys, urllib.request
from pathlib import Path

DEFAULT_KEY = "hounded-ai"

def main():
    print("=" * 58)
    print("  hounded-ai — Kali setup wizard")
    print("=" * 58)

    print("\n[1/2] Colab endpoint")
    print("  Paste the ENDPOINT=... line printed by Colab's start.py.")
    print("  Example: https://xxxx.trycloudflare.com/v1/chat/completions")
    endpoint = input("\n  ENDPOINT: ").strip()
    if not endpoint:
        sys.exit("  endpoint required — aborting")

    print("\n[2/2] API key")
    print(f"  Default: {DEFAULT_KEY}  (press Enter to accept)")
    api_key = input("  API_KEY: ").strip() or DEFAULT_KEY

    env_path = Path(__file__).parent / "agent.env"
    env_path.write_text(
        f"AGENT_ENDPOINT={endpoint}\n"
        f"AGENT_API_KEY={api_key}\n"
        f"AGENT_MODEL=abliterated\n"
    )
    print(f"\n[+] wrote {env_path}")

    print("\n[*] verifying endpoint...")
    try:
        req = urllib.request.Request(
            endpoint,
            data=json.dumps({
                "model": "abliterated",
                "messages": [{"role": "user", "content": "hi"}],
                "max_tokens": 5, "temperature": 0,
            }).encode(),
            headers={"Content-Type": "application/json",
                     "Authorization": f"Bearer {api_key}"},
        )
        with urllib.request.urlopen(req, timeout=30) as r:
            j = json.loads(r.read())
        reply = j["choices"][0]["message"]["content"][:60]
        print(f"[+] connected — model replied: {reply!r}")
        print("\n[*] next:  python3 agent.py --task 'nmap -sV scanme.nmap.org'")
    except Exception as e:
        print(f"[!] verification failed: {e}")
        print("    agent.env is written — endpoint may still be booting.")
        print("    Try:  python3 agent.py --check")
        print("    If it still fails, re-run configure.py with a fresh URL.")


if __name__ == "__main__":
    main()
