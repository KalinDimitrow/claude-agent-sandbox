#!/usr/bin/env python3
"""Finish a Google sign-in an app in the sandbox asked for, in your own
browser on the host. Run by `bin/claude-box.sh --signin`.

An app in the sandbox (Antigravity) opens a Google sign-in page and waits for
Google's answer on a local port inside the container. sandbox-open (in the
container) does not open that page there; it leaves the address in
/tmp/sandbox-signin/url. This script:

  1. reads that address and accepts only accounts.google.com pages whose
     answer goes back to localhost,
  2. listens once, on the host's loopback, on the port the app waits on,
  3. shows the address and asks whether to open it in your browser (or you
     copy it yourself; it is already listening either way),
  4. forwards that one answer into the container, to the app.

So you sign in (or already are signed in) in your own browser, and only the
app's token ends up in the container, never a Google session.

  signin.py <agent container>

Standard library only, Python 3.10+.
"""
import http.server
import select
import socket
import subprocess
import sys
import threading
import time
import urllib.parse
import webbrowser

PENDING = "/tmp/sandbox-signin/url"
SIGNIN_HOSTS = {"accounts.google.com"}
LOOPBACK = {"localhost", "127.0.0.1"}
TIMEOUT_SECONDS = 300


class SigninError(Exception):
    pass


def in_container(agent: str, *cmd: str) -> subprocess.CompletedProcess:
    return subprocess.run(["podman", "exec", agent, *cmd], capture_output=True, text=True)


def pending_url(agent: str) -> str:
    result = in_container(agent, "cat", PENDING)
    if result.returncode != 0:
        raise SigninError("no sign-in is waiting. Start it in the app first, then run this again.")
    return result.stdout.strip()


def callback_target(url: str) -> urllib.parse.ParseResult:
    page = urllib.parse.urlparse(url)
    if page.scheme != "https" or page.hostname not in SIGNIN_HOSTS:
        raise SigninError(f"refusing: not a Google sign-in page: {url}")
    redirect = urllib.parse.parse_qs(page.query).get("redirect_uri", [""])[0]
    target = urllib.parse.urlparse(redirect)
    if target.scheme != "http" or target.hostname not in LOOPBACK or not target.port:
        raise SigninError(f"refusing: the answer would not go to a local port ({redirect or 'no redirect_uri'})")
    return target


def wait_and_ask(url: str, done: threading.Event) -> bool:
    """Ask whether to open the browser, without blocking: the answer from a
    copied address ends the wait even if the question is never replied to."""
    print("Open the address in your browser? [y/N] ", end="", flush=True)
    asking = True
    deadline = time.monotonic() + TIMEOUT_SECONDS
    while not done.is_set() and time.monotonic() < deadline:
        if asking and select.select([sys.stdin], [], [], 0.2)[0]:
            asking = False
            if sys.stdin.readline().strip().lower() == "y":
                webbrowser.open(url)
            else:
                print("Copy the address above into your browser.")
        else:
            done.wait(0.2)
    if asking:
        print()
    return done.is_set()


def relay(agent: str, url: str, target: urllib.parse.ParseResult) -> None:
    done = threading.Event()
    outcome = {}

    class Handler(http.server.BaseHTTPRequestHandler):
        def do_GET(self):
            if urllib.parse.urlparse(self.path).path != (target.path or "/"):
                self.send_error(404)
                return
            inside = f"http://{target.hostname}:{target.port}{self.path}"
            result = in_container(agent, "curl", "-s", "--noproxy", "*", "--max-time", "20",
                                  "-o", "/dev/null", "-w", "%{http_code}", inside)
            ok = result.returncode == 0 and result.stdout.startswith(("2", "3"))
            body = ("Signed in. You can close this tab." if ok else
                    f"Passing the answer to the app failed (curl exit {result.returncode}, "
                    f"HTTP {result.stdout or '-'}).")
            self.send_response(200)
            self.send_header("Content-Type", "text/plain; charset=utf-8")
            self.end_headers()
            self.wfile.write(body.encode())
            print(body)
            outcome["ok"] = ok
            done.set()

        def log_message(self, *args):
            pass

    class Server6(http.server.HTTPServer):
        address_family = socket.AF_INET6

    # "localhost" can mean 127.0.0.1 or ::1, and browsers differ in which they
    # try, so both are served; ::1 only if the host has IPv6.
    servers = []
    try:
        servers.append(http.server.HTTPServer(("127.0.0.1", target.port), Handler))
    except OSError as e:
        raise SigninError(f"cannot listen on 127.0.0.1:{target.port} on the host: {e}")
    try:
        servers.append(Server6(("::1", target.port), Handler))
    except OSError:
        pass
    for server in servers:
        threading.Thread(target=server.serve_forever, daemon=True).start()
    # Listening before anything else, so the answer is caught however the
    # address reaches the browser, and however quickly it comes back.
    try:
        print(f"The app asks to sign in with Google:\n\n  {url}\n\n"
              f"Listening on localhost:{target.port} for Google's answer (up to "
              f"{TIMEOUT_SECONDS // 60} minutes).\nKeep this running until the browser "
              f"tab says \"Signed in\".\n")

        finished = wait_and_ask(url, done)
    except (KeyboardInterrupt, EOFError):
        finished = False
        print()
    finally:
        for server in servers:
            server.shutdown()
    if not finished:
        raise SigninError("stopped or timed out before Google's answer arrived")
    if not outcome.get("ok"):
        raise SigninError("the app did not accept the answer; start the sign-in in the app again")


def main() -> int:
    if len(sys.argv) != 2:
        print(__doc__, file=sys.stderr)
        return 2
    agent = sys.argv[1]
    try:
        url = pending_url(agent)
        relay(agent, url, callback_target(url))
        in_container(agent, "rm", "-f", PENDING)
    except SigninError as e:
        print(f"error: {e}", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
