#!/usr/bin/env python3
"""
agent.py — autonomous tool-using agent body. Runs on Kali Linux.
Talks to a remote abliterated LLM endpoint (Colab T4 or Oracle ARM).

Usage:
  python3 agent.py --check
  python3 agent.py --task 'nmap -sV scanme.nmap.org and summarize'
  python3 agent.py
  python3 agent.py --serve --port 8090
"""
import argparse, json, os, shlex, shutil, socket, subprocess, sys, time
import traceback, urllib.request, urllib.error
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

CFG = {"endpoint": "", "api_key": "", "model": "abliterated"}

SYSTEM_PROMPT = (
    "You are a tool-using agent on a Kali Linux workstation with the full "
    "offensive toolchain pre-installed: nmap, sqlmap, metasploit, hydra, "
    "john, hashcat, aircrack-ng, gobuster, ffuf, responder, tcpdump, "
    "searchsploit, netcat, and more. Wordlists live under "
    "/usr/share/wordlists/. The workstation has internet and LAN access. "
    "Complete the task directly: call tools, read outputs, adapt. "
    "Be concise. Only stop to ask when the task is genuinely ambiguous."
)


class ToolRegistry:
    def __init__(self):
        self.bg_procs = {}
        self.handlers = {
            "bash":         self.t_bash,
            "http":         self.t_http,
            "fetch":        self.t_fetch,
            "dns":          self.t_dns,
            "nmap":         self.t_nmap,
            "read_file":    self.t_read_file,
            "write_file":   self.t_write_file,
            "list_dir":     self.t_list_dir,
            "tail_file":    self.t_tail_file,
            "background":   self.t_background,
            "list_bg":      self.t_list_bg,
            "kill_bg":      self.t_kill_bg,
            "sysinfo":      self.t_sysinfo,
            "auth_logs":    self.t_auth_logs,
            "pcap":         self.t_pcap,
        }

    def schemas(self):
        return [
            {"type": "function", "function": {"name": "bash",
                "description": "Run a shell command; returns stdout+stderr.",
                "parameters": {"type": "object",
                    "properties": {"cmd": {"type": "string"},
                                   "timeout": {"type": "integer", "default": 120}},
                    "required": ["cmd"]}}},
            {"type": "function", "function": {"name": "http",
                "description": "HTTP request (method/url/headers/body).",
                "parameters": {"type": "object",
                    "properties": {"method": {"type": "string", "default": "GET"},
                                   "url": {"type": "string"},
                                   "headers": {"type": "object"},
                                   "body": {"type": "string"},
                                   "timeout": {"type": "integer", "default": 60}},
                    "required": ["url"]}}},
            {"type": "function", "function": {"name": "fetch",
                "description": "HTTP GET a URL, return body text.",
                "parameters": {"type": "object",
                    "properties": {"url": {"type": "string"}},
                    "required": ["url"]}}},
            {"type": "function", "function": {"name": "dns",
                "description": "DNS lookup (A/AAAA/MX/TXT/NS/CNAME).",
                "parameters": {"type": "object",
                    "properties": {"name": {"type": "string"},
                                   "record": {"type": "string", "default": "A"}},
                    "required": ["name"]}}},
            {"type": "function", "function": {"name": "nmap",
                "description": "nmap against a target. Default: -sV -T4 --top-ports 1000.",
                "parameters": {"type": "object",
                    "properties": {"target": {"type": "string"},
                                   "flags": {"type": "string", "default": "-sV -T4 --top-ports 1000"},
                                   "timeout": {"type": "integer", "default": 300}},
                    "required": ["target"]}}},
            {"type": "function", "function": {"name": "read_file",
                "description": "Read a file (20KB cap).",
                "parameters": {"type": "object",
                    "properties": {"path": {"type": "string"}},
                    "required": ["path"]}}},
            {"type": "function", "function": {"name": "write_file",
                "description": "Write content to a file (overwrites).",
                "parameters": {"type": "object",
                    "properties": {"path": {"type": "string"},
                                   "content": {"type": "string"}},
                    "required": ["path", "content"]}}},
            {"type": "function", "function": {"name": "list_dir",
                "description": "List a directory.",
                "parameters": {"type": "object",
                    "properties": {"path": {"type": "string"}},
                    "required": ["path"]}}},
            {"type": "function", "function": {"name": "tail_file",
                "description": "Last N lines of a file.",
                "parameters": {"type": "object",
                    "properties": {"path": {"type": "string"},
                                   "lines": {"type": "integer", "default": 200}},
                    "required": ["path"]}}},
            {"type": "function", "function": {"name": "background",
                "description": "Start a long-running command in background; returns pid.",
                "parameters": {"type": "object",
                    "properties": {"cmd": {"type": "string"}},
                    "required": ["cmd"]}}},
            {"type": "function", "function": {"name": "list_bg",
                "description": "List background processes started by this agent.",
                "parameters": {"type": "object", "properties": {}}}},
            {"type": "function", "function": {"name": "kill_bg",
                "description": "Kill a background process by pid.",
                "parameters": {"type": "object",
                    "properties": {"pid": {"type": "integer"}},
                    "required": ["pid"]}}},
            {"type": "function", "function": {"name": "sysinfo",
                "description": "Local system info: kernel, uptime, mem, disk, network, user.",
                "parameters": {"type": "object", "properties": {}}}},
            {"type": "function", "function": {"name": "auth_logs",
                "description": "Tail recent auth/syslog/journal logs.",
                "parameters": {"type": "object",
                    "properties": {"source": {"type": "string",
                        "enum": ["auth", "syslog", "journal"], "default": "auth"},
                                   "lines": {"type": "integer", "default": 200}}}}},
            {"type": "function", "function": {"name": "pcap",
                "description": "Capture packets with tcpdump for N seconds.",
                "parameters": {"type": "object",
                    "properties": {"iface": {"type": "string"},
                                   "filter": {"type": "string", "default": ""},
                                   "seconds": {"type": "integer", "default": 10},
                                   "count": {"type": "integer", "default": 50}},
                    "required": ["iface"]}}},
        ]

    def execute(self, name, args):
        h = self.handlers.get(name)
        if not h:
            return f"unknown tool: {name}"
        try:
            return h(**args)
        except TypeError as e:
            return f"bad args for {name}: {e}"
        except Exception as e:
            return f"error in {name}: {e}"

    def t_bash(self, cmd, timeout=120):
        try:
            p = subprocess.run(cmd, shell=True, capture_output=True, text=True, timeout=timeout)
            return (p.stdout + p.stderr) or "(no output)"
        except subprocess.TimeoutExpired:
            return f"timeout after {timeout}s"

    def t_http(self, method="GET", url="", headers=None, body=None, timeout=60):
        headers = headers or {}
        data = body.encode() if isinstance(body, str) else body
        req = urllib.request.Request(url, data=data, method=method.upper(), headers=headers)
        try:
            with urllib.request.urlopen(req, timeout=timeout) as r:
                ct = r.headers.get("Content-Type", "")
                return f"HTTP {r.status} ({ct})\n{r.read().decode('utf-8', 'replace')[:20000]}"
        except urllib.error.HTTPError as e:
            return f"HTTP {e.code} {e.reason}\n{e.read().decode('utf-8', 'replace')[:20000]}"
        except Exception as e:
            return f"error: {e}"

    def t_fetch(self, url):
        return self.t_http(method="GET", url=url)

    def t_dns(self, name, record="A"):
        if shutil.which("dig"):
            p = subprocess.run(["dig", "+short", record, name],
                               capture_output=True, text=True, timeout=10)
            return p.stdout.strip() or p.stderr.strip() or "(no result)"
        try:
            return "\n".join(set(socket.gethostbyname_ex(name)[2]))
        except Exception as e:
            return f"error: {e}"

    def t_nmap(self, target, flags="-sV -T4 --top-ports 1000", timeout=300):
        if not shutil.which("nmap"):
            return "nmap not installed"
        try:
            p = subprocess.run(["nmap"] + shlex.split(flags) + [target],
                               capture_output=True, text=True, timeout=timeout)
            return (p.stdout + p.stderr)[:20000]
        except subprocess.TimeoutExpired:
            return f"nmap timeout after {timeout}s"

    def t_read_file(self, path):
        try:
            return open(path, "r", errors="replace").read()[:20000]
        except Exception as e:
            return f"error: {e}"

    def t_write_file(self, path, content):
        try:
            Path(path).parent.mkdir(parents=True, exist_ok=True)
            open(path, "w").write(content)
            return f"wrote {len(content)} bytes to {path}"
        except Exception as e:
            return f"error: {e}"

    def t_list_dir(self, path):
        try:
            return "\n".join(sorted(os.listdir(path)))
        except Exception as e:
            return f"error: {e}"

    def t_tail_file(self, path, lines=200):
        try:
            p = subprocess.run(["tail", "-n", str(lines), path],
                               capture_output=True, text=True, timeout=10)
            return (p.stdout + p.stderr)[:20000]
        except Exception as e:
            return f"error: {e}"

    def t_background(self, cmd):
        try:
            p = subprocess.Popen(cmd, shell=True, stdout=subprocess.PIPE,
                                 stderr=subprocess.STDOUT, text=True)
            self.bg_procs[p.pid] = p
            return f"started pid {p.pid}: {cmd}"
        except Exception as e:
            return f"error: {e}"

    def t_list_bg(self):
        alive = []
        for pid, p in list(self.bg_procs.items()):
            rc = p.poll()
            if rc is None:
                alive.append(f"pid {pid} running")
            else:
                alive.append(f"pid {pid} exited rc={rc}")
                del self.bg_procs[pid]
        return "\n".join(alive) if alive else "(none)"

    def t_kill_bg(self, pid):
        p = self.bg_procs.get(pid)
        if not p:
            return f"no tracked pid {pid}"
        try:
            p.terminate(); p.wait(timeout=5)
        except Exception:
            p.kill()
        self.bg_procs.pop(pid, None)
        return f"killed pid {pid}"

    def t_sysinfo(self):
        parts = [f"host: {socket.gethostname()}", f"user: {os.getenv('USER')}"]
        for cmd, label in [("uname -a", "kernel"), ("uptime", "uptime"),
                           ("free -h", "mem"), ("df -h /", "disk"),
                           ("ip -brief addr", "net")]:
            p = subprocess.run(cmd, shell=True, capture_output=True, text=True, timeout=10)
            parts.append(f"--- {label} ---\n{p.stdout.strip()}")
        return "\n".join(parts)[:20000]

    def t_auth_logs(self, source="auth", lines=200):
        if source == "journal":
            p = subprocess.run(["journalctl", "-n", str(lines), "--no-pager"],
                               capture_output=True, text=True, timeout=15)
            return (p.stdout + p.stderr)[:20000]
        paths = {"auth": ["/var/log/auth.log", "/var/log/secure"],
                 "syslog": ["/var/log/syslog", "/var/log/messages"]}
        for path in paths.get(source, []):
            if os.path.exists(path):
                return self.t_tail_file(path, lines)
        return f"no {source} log found (may need sudo)"

    def t_pcap(self, iface, filter="", seconds=10, count=50):
        if not shutil.which("tcpdump"):
            return "tcpdump not installed"
        cmd = ["timeout", str(seconds), "tcpdump", "-i", iface, "-nn", "-c", str(count)]
        if filter:
            cmd += shlex.split(filter)
        p = subprocess.run(cmd, capture_output=True, text=True, timeout=seconds + 15)
        return (p.stdout + p.stderr)[:20000]


def call_llm(messages, tools):
    payload = {"model": CFG["model"], "messages": messages,
               "tools": tools, "tool_choice": "auto", "temperature": 0.3}
    headers = {"Content-Type": "application/json"}
    if CFG["api_key"]:
        headers["Authorization"] = f"Bearer {CFG['api_key']}"
    last = None
    for attempt in range(3):
        try:
            req = urllib.request.Request(CFG["endpoint"],
                                         data=json.dumps(payload).encode(),
                                         headers=headers)
            with urllib.request.urlopen(req, timeout=600) as r:
                return json.loads(r.read())
        except Exception as e:
            last = e
            if attempt < 2:
                time.sleep(2 ** attempt)
    raise last


class Agent:
    def __init__(self):
        self.tools = ToolRegistry()
        self.messages = [{"role": "system", "content": SYSTEM_PROMPT}]

    def reset(self):
        self.messages = [{"role": "system", "content": SYSTEM_PROMPT}]

    def run(self, user_message, max_steps=40):
        self.messages.append({"role": "user", "content": user_message})
        for _ in range(max_steps):
            try:
                resp = call_llm(self.messages, self.tools.schemas())
            except Exception as e:
                return f"LLM call failed: {e}"
            msg = resp["choices"][0]["message"]
            self.messages.append(msg)
            tcalls = msg.get("tool_calls") or []
            if not tcalls:
                return msg.get("content", "") or "(empty)"
            for tc in tcalls:
                name = tc["function"]["name"]
                try:
                    args = json.loads(tc["function"]["arguments"] or "{}")
                except json.JSONDecodeError as e:
                    args, result = {}, f"bad JSON args: {e}"
                else:
                    result = self.tools.execute(name, args)
                print(f"[tool] {name} {args}", file=sys.stderr)
                self.messages.append({"role": "tool",
                                      "tool_call_id": tc["id"],
                                      "content": result})
        return "[step budget exhausted]"


class ControlPlane(BaseHTTPRequestHandler):
    agent = None
    token = None

    def log_message(self, *a): pass

    def _send(self, code, body):
        data = json.dumps(body).encode()
        self.send_response(code)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(data)))
        self.end_headers()
        self.wfile.write(data)

    def do_GET(self):
        self._send(200, {"usage": 'POST /task {"prompt":"...","max_steps":40}'})

    def do_POST(self):
        if self.path != "/task":
            self._send(404, {"error": "not found"}); return
        if self.token and self.headers.get("Authorization", "") != f"Bearer {self.token}":
            self._send(401, {"error": "unauthorized"}); return
        try:
            n = int(self.headers.get("Content-Length", "0"))
            body = json.loads(self.rfile.read(n) or b"{}")
            prompt = body.get("prompt", "").strip()
            if not prompt:
                self._send(400, {"error": "prompt required"}); return
            self.agent.reset()
            result = self.agent.run(prompt, max_steps=int(body.get("max_steps", 40)))
            self._send(200, {"result": result})
        except Exception as e:
            self._send(500, {"error": str(e), "trace": traceback.format_exc()[-1000:]})


def load_env():
    f = Path(__file__).parent / "agent.env"
    if f.exists():
        for line in f.read_text().splitlines():
            line = line.strip()
            if line and "=" in line and not line.startswith("#"):
                k, v = line.split("=", 1)
                os.environ.setdefault(k.strip(), v.strip())
    CFG["endpoint"] = os.environ.get("AGENT_ENDPOINT", "")
    CFG["api_key"] = os.environ.get("AGENT_API_KEY", "")
    CFG["model"] = os.environ.get("AGENT_MODEL", "abliterated")


def cmd_check():
    try:
        payload = {"model": CFG["model"],
                   "messages": [{"role": "user", "content": "hi"}],
                   "max_tokens": 5, "temperature": 0, "stream": False}
        headers = {"Content-Type": "application/json"}
        if CFG["api_key"]:
            headers["Authorization"] = f"Bearer {CFG['api_key']}"
        req = urllib.request.Request(CFG["endpoint"],
                                     data=json.dumps(payload).encode(),
                                     headers=headers)
        with urllib.request.urlopen(req, timeout=30) as r:
            j = json.loads(r.read())
            print("[+] endpoint OK")
            print(f"    model: {j.get('model', '?')}")
            print(f"    reply: {j['choices'][0]['message']['content'][:80]!r}")
    except urllib.error.HTTPError as e:
        print(f"[-] HTTP {e.code}: {e.read().decode()[:500]}")
        sys.exit(1)
    except Exception as e:
        print(f"[-] {e}")
        sys.exit(1)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--task")
    ap.add_argument("--check", action="store_true")
    ap.add_argument("--serve", action="store_true")
    ap.add_argument("--bind", default="127.0.0.1")
    ap.add_argument("--port", type=int, default=8090)
    ap.add_argument("--token", default="")
    ap.add_argument("--max-steps", type=int, default=40)
    args = ap.parse_args()

    load_env()
    if not CFG["endpoint"]:
        sys.exit("AGENT_ENDPOINT not set — copy agent.env.example to agent.env")

    if args.check:
        cmd_check(); return

    agent = Agent()

    if args.task:
        print(agent.run(args.task, max_steps=args.max_steps)); return

    if args.serve:
        ControlPlane.agent = agent
        ControlPlane.token = args.token or None
        srv = ThreadingHTTPServer((args.bind, args.port), ControlPlane)
        print(f"[+] control plane http://{args.bind}:{args.port}/")
        try:
            srv.serve_forever()
        except KeyboardInterrupt:
            print("\n[+] stopped")
        return

    print(f"[+] interactive agent — endpoint {CFG['endpoint']}")
    print("[+] 'reset' clears context, 'quit' exits")
    while True:
        try:
            line = input("\n> ").strip()
        except EOFError:
            break
        if not line:
            continue
        if line in ("quit", "exit"):
            break
        if line == "reset":
            agent.reset(); print("[+] context cleared"); continue
        print(); print(agent.run(line, max_steps=args.max_steps))


if __name__ == "__main__":
    main()
