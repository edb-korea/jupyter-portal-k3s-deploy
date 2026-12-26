#!/usr/bin/env python3
"""End-to-end test through the Ingress, using the same pages and API calls as the browser.

sign up -> refused before approval -> admin approves -> request Jupyter -> open the URL
-> user releases it -> request again -> admin sees it and force-stops it -> clean up.
Run on the k3s VM (needs kubectl). Creates and deletes a temporary user.
"""
import base64
import http.client
import http.cookiejar
import json
import os
import secrets
import ssl
import subprocess
import sys
import time
import urllib.error
import urllib.parse
import urllib.request

BASE = os.environ.get("PORTAL_URL", "https://127.0.0.1/jupyter").rstrip("/")
NS = "jupyter"


def kubectl(*args):
    return subprocess.run(["kubectl", "-n", NS, *args], check=True, capture_output=True, text=True).stdout


# run inside the notebook container
DATA_CHECKS = [
    ("notebook queries WarehousePG",
     "import psycopg2; c = psycopg2.connect('').cursor(); c.execute('select 1'); print(c.fetchone()[0])", "1"),
    ("notebook lists MinIO buckets", "import boto3; boto3.client('s3').list_buckets(); print('ok')", "ok"),
    ("other private ports stay blocked",  # the k3s host's sshd
     "import socket; s = socket.socket(); s.settimeout(4); print(s.connect_ex(('NODE_IP', 22)) != 0)", "True"),
]


class Session:
    def __init__(self):
        self.jar = http.cookiejar.CookieJar()
        tls = ssl._create_unverified_context()  # Traefik's default certificate is self-signed
        self.opener = urllib.request.build_opener(
            urllib.request.HTTPSHandler(context=tls), urllib.request.HTTPCookieProcessor(self.jar))

    def request(self, path, method="GET", form=None, api=False):
        """Returns (status, final url, body)."""
        headers = {"Referer": f"{BASE}/hub/home"}
        xsrf = next((c.value for c in self.jar if c.name == "_xsrf" and c.path.endswith("/hub/")), "")
        data = None
        if form is not None:
            data = urllib.parse.urlencode({**form, "_xsrf": xsrf}).encode()
        if api:
            headers["X-XSRFToken"] = xsrf
        req = urllib.request.Request(BASE + path, data=data, method=method, headers=headers)
        try:
            with self.opener.open(req, timeout=60) as r:
                return r.status, r.geturl(), r.read().decode(errors="replace")
        except urllib.error.HTTPError as e:
            return e.code, e.geturl(), e.read().decode(errors="replace")

    def login(self, user, password):
        self.request("/hub/login")
        self.request("/hub/login", "POST", {"username": user, "password": password})
        return self.request("/hub/home")[1].endswith("/hub/home")


def check(name, ok, detail=""):
    print(f"  {'ok  ' if ok else 'FAIL'} {name}", flush=True)
    if not ok:
        raise SystemExit(f"FAILED: {name} {detail}")


def wait(name, condition, timeout=90):
    end = time.time() + timeout
    while not condition():
        if time.time() > end:
            check(name, False, "(timeout)")
        time.sleep(1)
    check(name, True)


def pods(user):
    items = json.loads(kubectl("get", "pods", "-l", "component=singleuser-server", "-o", "json"))["items"]
    return [p["metadata"]["name"] for p in items
            if p["metadata"]["annotations"].get("hub.jupyter.org/username") == user]


def kernel_handshake(member, user):
    """Starts a kernel and returns the status of the WebSocket upgrade through the Ingress."""
    body = member.request(f"/hub/api/users/{user}/tokens", "POST", api=True)[2]
    auth = {"Authorization": "token " + json.loads(body)["token"]}
    url = urllib.parse.urlsplit(BASE)

    def call(method, path, headers):
        conn = http.client.HTTPSConnection(url.netloc, timeout=20, context=ssl._create_unverified_context())
        conn.request(method, f"{url.path}/user/{user}/api/kernels{path}", headers=headers)
        return conn.getresponse()

    kernel = json.loads(call("POST", "", auth).read())["id"]
    return call("GET", f"/{kernel}/channels", {
        **auth, "Connection": "Upgrade", "Upgrade": "websocket", "Sec-WebSocket-Version": "13",
        "Sec-WebSocket-Key": base64.b64encode(os.urandom(16)).decode()}).status


def main():
    user, password = "e2e-" + secrets.token_hex(4), secrets.token_hex(12)
    admin_password = base64.b64decode(
        kubectl("get", "secret", "jupyter-portal-admin", "-o", "jsonpath={.data.password}")).decode()
    signup = {"username": user, "signup_password": password, "signup_password_confirmation": password}

    admin, member = Session(), Session()
    check("admin login", admin.login("admin", admin_password), "(password changed in the portal?)")
    created = False
    try:
        check("portal opens without a trailing slash", Session().request("")[0] == 200)
        member.request("/hub/signup")
        member.request("/hub/signup", "POST", signup)
        created = True
        check("login refused before approval", not member.login(user, password))
        admin.request(f"/hub/authorize/{user}")
        check("login after approval", member.login(user, password))
        check("login does not start a container", not pods(user))
        check("normal user cannot open the admin page", member.request("/hub/admin")[0] == 403)

        def ready():
            return json.loads(member.request(f"/hub/api/users/{user}", api=True)[2])["servers"].get("", {}).get("ready")

        def start():
            link = f"/hub/spawn/{user}"  # the button on the home page
            check("home offers the request button", f'href="/jupyter{link}"' in member.request("/hub/home")[2])
            status, url, body = member.request(link)
            check("Jupyter requested", status == 200, f"{status} {url} {body[:300]}")
            wait("Jupyter container is ready", ready)

        start()
        check("container is running", len(pods(user)) == 1)
        home = member.request("/hub/home")[2]
        check("home shows the access URL", f'id="server-url" href="/jupyter/user/{user}/"' in home)
        status, url, _ = member.request(f"/user/{user}/lab")
        check("JupyterLab opens at the URL", status == 200 and f"/user/{user}/lab" in url, f"{status} {url}")
        check("notebook kernel is reachable (WebSocket)", kernel_handshake(member, user) == 101)
        kubectl("exec", pods(user)[0], "-c", "notebook", "--", "sh", "-c", "echo kept > /home/jovyan/e2e.txt")
        node_ip = kubectl("get", "nodes", "-o",
                          "jsonpath={.items[0].status.addresses[?(@.type=='InternalIP')].address}").split()[0]
        for name, code, expected in DATA_CHECKS:
            code = code.replace("NODE_IP", node_ip)
            out = kubectl("exec", pods(user)[0], "-c", "notebook", "--", "python", "-W", "ignore", "-c", code)
            check(name, out.strip() == expected, out)
        outsider = Session().request(f"/user/{user}/lab")[1]
        check("the URL requires login", "/hub/login" in outsider, outsider)

        status, _, body = member.request(f"/hub/api/users/{user}/server", "DELETE", api=True)
        check("user releases Jupyter", status in (202, 204), f"{status} {body[:300]}")
        wait("container is gone", lambda: not pods(user))

        start()
        kept = kubectl("exec", pods(user)[0], "-c", "notebook", "--", "cat", "/home/jovyan/e2e.txt")
        check("files survived the release", kept.strip() == "kept")
        check("admin page opens", admin.request("/hub/admin")[0] == 200)
        active = json.loads(admin.request("/hub/api/users?state=active", api=True)[2])
        check("admin sees the running container", user in [u["name"] for u in active])
        status, _, body = admin.request(f"/hub/api/users/{user}/server", "DELETE", api=True)
        check("admin force-stops it", status in (202, 204), f"{status} {body[:300]}")
        wait("container is gone", lambda: not pods(user))
    finally:
        if created:
            # deletes the account, its container and its PVC
            wait_until = time.time() + 60
            while True:
                status = admin.request(f"/hub/api/users/{user}", "DELETE", api=True)[0]
                if status in (204, 404) or time.time() > wait_until:
                    break
                time.sleep(3)
            print(f"  cleanup of {user}: HTTP {status}")
            if status == 404:
                admin.request(f"/hub/discard/{user}")
    print("ALL OK")


if __name__ == "__main__":
    sys.exit(main())
