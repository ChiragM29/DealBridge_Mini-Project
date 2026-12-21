"""Send a `docker save` export to the Azure container registry straight from Windows, in resumable 8 MB pieces.

deploy_azure.ps1 -DirectUpload uses it. On 21 Dec 2026 Docker Desktop's own upload, which goes through Docker's virtual
machine, managed 0.09 MB/s on the team's Wi-Fi and timed out, while Windows itself sent about 0.55 MB/s to the registry
(East Asia). A connection started fast and then slowed to a trickle after a few pieces, so every piece goes on a new
connection with a time limit. Two uploads side by side did not go faster.

    python push_image.py <image.tar> <registry name> <repository> <tag> [<tag> ...]

The registry token comes from the Azure CLI sign-in (az acr login --expose-token) and is never printed or saved.
"""
import io
import json
import os
import shutil
import subprocess
import sys
import tarfile
import time

import requests

CHUNK = 8 * 1024 * 1024
MIN_RATE = 0.15 * 1024 * 1024  # bytes a second: a piece sent slower than this is dropped and sent again
AZ = r"C:\Program Files\Microsoft SDKs\Azure\CLI2\wbin\az.cmd"
if not os.path.exists(AZ):
    AZ = shutil.which("az") or "az"

tar_path, registry, repo, tags = sys.argv[1], sys.argv[2], sys.argv[3], sys.argv[4:]
server = f"{registry}.azurecr.io"
base = f"https://{server}"
session = requests.Session()
state = {"refresh": None, "access": None}


class Deadline(io.BytesIO):
    """A piece of the upload that refuses to be read after its time is up, which stops a connection that has slowed to a
    trickle (the socket's own time limit never fires while a few bytes still get through)."""

    def __init__(self, data, seconds):
        super().__init__(data)
        self.until = time.time() + seconds

    def read(self, size=-1):
        if time.time() > self.until:
            raise TimeoutError("this piece is taking too long")
        return super().read(size)


def log(text):
    print(time.strftime("%H:%M:%S"), text, flush=True)


def refresh_token():
    out = subprocess.run([AZ, "acr", "login", "-n", registry, "--expose-token", "-o", "json", "--only-show-errors"],
                         capture_output=True, text=True)
    if out.returncode != 0:
        raise SystemExit("Could not get a registry token: is the subscription's owner signed in (az login)?")
    state["refresh"] = json.loads(out.stdout)["accessToken"]


def access_token():
    for _ in range(2):
        if not state["refresh"]:
            refresh_token()
        r = session.post(f"{base}/oauth2/token", timeout=60, data={
            "grant_type": "refresh_token", "service": server,
            "scope": f"repository:{repo}:pull,push", "refresh_token": state["refresh"]})
        if r.status_code == 200:
            state["access"] = r.json()["access_token"]
            return
        state["refresh"] = None
    raise SystemExit(f"The registry refused the token ({r.status_code}).")


def call(method, url, data=None, headers=None):
    """One registry request: a fresh token on 401, and up to 12 tries when the network drops."""
    if not url.startswith("http"):
        url = base + url
    for _ in range(12):
        if not state["access"]:
            access_token()
        h = dict(headers or {})
        h["Authorization"] = "Bearer " + state["access"]
        h["Connection"] = "close"  # a new connection for every request: a long-lived one slowed to a trickle
        # a file-like body is sent in 8 KB blocks (a bytes body goes out in one sendall() that must finish within the
        # connect limit); Deadline drops a piece that is too slow
        body = Deadline(data, max(60, len(data) / MIN_RATE)) if data else None
        try:
            r = session.request(method, url, data=body, headers=h, timeout=(20, 120))
        except (requests.RequestException, OSError) as e:
            log(f"  network problem ({type(e).__name__}); trying again")
            time.sleep(2)
            continue
        if r.status_code == 401:
            state["access"] = None
            continue
        return r
    raise SystemExit(f"{method} {url.split('?')[0]} kept failing; run the script again (finished parts are kept).")


def push_blob(tf, digest, size):
    if call("HEAD", f"/v2/{repo}/blobs/{digest}").status_code == 200:
        log(f"{digest[7:19]} {size:>12,} bytes: already in the registry")
        return
    started = time.time()
    r = call("POST", f"/v2/{repo}/blobs/uploads/")
    if r.status_code != 202:
        raise SystemExit(f"Could not start an upload: {r.status_code} {r.text[:200]}")
    location, sent = r.headers["Location"], 0
    data = tf.extractfile("blobs/sha256/" + digest.split(":")[1])
    while sent < size:
        data.seek(sent)
        piece = data.read(min(CHUNK, size - sent))
        r = call("PATCH", location, data=piece, headers={
            "Content-Type": "application/octet-stream",
            "Content-Range": f"{sent}-{sent + len(piece) - 1}",
            "Content-Length": str(len(piece))})
        if r.status_code == 202:
            location = r.headers.get("Location", location)
            sent += len(piece)
            log(f"{digest[7:19]} {sent:>12,} of {size:,} bytes ({sent / max(time.time() - started, 0.1) / 1048576:.2f} MB/s)")
            continue
        # the piece did not land: ask the registry how much it has and carry on from there, or start this part again
        status = call("GET", location)
        rng = status.headers.get("Range", "")
        if status.status_code == 204 and "-" in rng:
            location, sent = status.headers.get("Location", location), int(rng.split("-")[1]) + 1
            log(f"  carrying on from {sent:,} after {r.status_code}")
        else:
            log(f"  the upload broke ({r.status_code}); starting this part again")
            location, sent, started = call("POST", f"/v2/{repo}/blobs/uploads/").headers["Location"], 0, time.time()
    r = call("PUT", location + ("&" if "?" in location else "?") + "digest=" + digest, headers={"Content-Length": "0"})
    if r.status_code not in (201, 204):
        raise SystemExit(f"The registry did not accept {digest[:19]}: {r.status_code} {r.text[:200]}")
    log(f"{digest[7:19]} done in {time.time() - started:.0f} s")


def main():
    tf = tarfile.open(tar_path)
    blob = lambda d: tf.extractfile("blobs/sha256/" + d.split(":")[1]).read()
    top_desc = json.loads(tf.extractfile("index.json").read())["manifests"][0]
    top = json.loads(blob(top_desc["digest"]))
    desc = top_desc
    if "manifests" in top:  # an image index: send the linux/amd64 image only
        desc = next(m for m in top["manifests"] if m.get("platform", {}).get("architecture") == "amd64")
    raw = blob(desc["digest"])
    manifest = json.loads(raw)
    total = sum(layer["size"] for layer in manifest["layers"]) + manifest["config"]["size"]
    log(f"image {desc['digest'][:19]}: {len(manifest['layers'])} layers, {total:,} bytes")
    t0 = time.time()
    for layer in sorted(manifest["layers"], key=lambda layer: layer["size"]):
        push_blob(tf, layer["digest"], layer["size"])
    push_blob(tf, manifest["config"]["digest"], manifest["config"]["size"])
    for tag in tags:
        r = call("PUT", f"/v2/{repo}/manifests/{tag}", data=raw, headers={"Content-Type": desc["mediaType"]})
        if r.status_code not in (201, 202):
            raise SystemExit(f"The registry did not take the image for {tag}: {r.status_code} {r.text[:200]}")
        log(f"tagged {server}/{repo}:{tag}")
    log(f"all sent in {time.time() - t0:.0f} s")


if __name__ == "__main__":
    main()
