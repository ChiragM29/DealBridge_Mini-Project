"""Put the DealBridge website on the internet for free, as a Hugging Face Space, or first write the Space's files into a folder to
try the same image with Docker on this laptop.

    python deploy_hf.py --folder space_build                 write the files only (then: docker build -t dealbridge space_build)
    python deploy_hf.py --space <your-hf-name>/dealbridge     upload them to that Space (it is made the first time)

Before the first upload, once: make a free account on huggingface.co, make an access token with "Write" permission (your picture >
Settings > Access Tokens) and log in on this laptop with   .venv\\Scripts\\hf.exe auth login   (paste the token; it is not shown).
After the first upload, give the Space the Groq key yourself: the Space's Settings > Variables and secrets > New secret, name
GROQ_API_KEY. Hugging Face then builds the image (about 10 minutes the first time) and the site opens at https://<name>-dealbridge.hf.space.

What is uploaded: the server and the code it runs (the .py files, ml/), the data it needs (data/, without the large real documents),
the built website (web/dist, rebuilt first if web/src changed), the recorded demo replies (runs/demo_replies.jsonl) and, from
deploy/huggingface, the Dockerfile, the server's requirements and their pinned versions (constraints.txt), prepare_space.py and the
Space's README. Never uploaded: .env (the keys), demo_users.txt (the passwords), the database, the tests, the virtual environment,
web/src and node_modules.
"""
import argparse
import shutil
import subprocess
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
DEPLOY = HERE / "deploy" / "huggingface"
MARKER = ".dealbridge-space"  # marks a folder this script wrote, so it may be replaced next time
NEVER = {".env", "demo_users.txt"}


def website_is_current() -> bool:
    built = HERE / "web" / "dist" / "index.html"
    if not built.exists():
        return False
    newest = max(p.stat().st_mtime for p in (HERE / "web" / "src").rglob("*") if p.is_file())
    return newest <= built.stat().st_mtime


def space_files() -> dict[str, Path]:
    """Path in the Space -> file on this laptop."""
    files = {p.name: p for p in HERE.glob("*.py") if p.name != Path(__file__).name}
    files |= {f"ml/{p.name}": p for p in (HERE / "ml").glob("*.py")}
    for p in (HERE / "data").rglob("*"):
        rel = p.relative_to(HERE).as_posix()
        if p.is_file() and not rel.startswith("data/real_documents/"):
            files[rel] = p
    files |= {p.relative_to(HERE).as_posix(): p for p in (HERE / "web" / "dist").rglob("*") if p.is_file()}
    files["runs/demo_replies.jsonl"] = HERE / "runs" / "demo_replies.jsonl"
    for name in ("Dockerfile", "requirements.txt", "constraints.txt", "prepare_space.py", "README.md"):
        files[name] = DEPLOY / name  # these replace the laptop's own requirements.txt and README.md in the Space
    bad = [k for k in files if Path(k).name in NEVER or k.endswith((".db", ".db-wal", ".db-shm"))]
    if bad:
        raise SystemExit(f"refusing to upload private files: {bad}")
    return dict(sorted(files.items()))


def site_url(space: str) -> str:
    """The Space's own address (its page on huggingface.co shows the site inside a frame)."""
    return "https://" + space.replace("/", "-").replace("_", "-").replace(".", "-").lower() + ".hf.space"


def content(dest: str, src: Path, url: str) -> bytes:
    data = src.read_bytes()
    return data.replace(b"{{SITE_URL}}", url.encode()) if dest == "README.md" else data


def write_folder(folder: Path, files: dict[str, Path]) -> None:
    if folder.exists() and any(folder.iterdir()):
        if not (folder / MARKER).exists():
            raise SystemExit(f"{folder} is not empty and was not written by this script; pick another folder.")
        shutil.rmtree(folder)
    for dest, src in files.items():
        out = folder / dest
        out.parent.mkdir(parents=True, exist_ok=True)
        out.write_bytes(content(dest, src, "http://localhost:7860"))
    (folder / MARKER).write_text("written by deploy_hf.py\n", encoding="utf8")
    (folder / ".dockerignore").write_text(MARKER + "\n", encoding="utf8")
    print(f"{len(files)} files written to {folder}")


def upload(space: str, files: dict[str, Path]) -> None:
    try:
        from huggingface_hub import CommitOperationAdd, CommitOperationDelete, HfApi
    except ImportError:
        raise SystemExit("Install the Hugging Face library first:  .venv\\Scripts\\python.exe -m pip install huggingface_hub")
    api = HfApi()
    try:
        who = api.whoami()["name"]
    except Exception:
        raise SystemExit("Not logged in to Hugging Face on this laptop. Run  .venv\\Scripts\\hf.exe auth login  and paste a Write token.")
    if "/" not in space:
        space = f"{who}/{space}"
    api.create_repo(space, repo_type="space", space_sdk="docker", exist_ok=True)
    there = set(api.list_repo_files(space, repo_type="space"))
    ops = [CommitOperationAdd(path_in_repo=dest, path_or_fileobj=content(dest, src, site_url(space))) for dest, src in files.items()]
    ops += [CommitOperationDelete(path_in_repo=old) for old in sorted(there - set(files) - {".gitattributes"})]
    print(f"uploading {len(files)} files to {space} (and removing {len(there - set(files) - {'.gitattributes'})} old ones)...")
    api.create_commit(space, repo_type="space", operations=ops, commit_message="Update DealBridge")
    print(f"\nDone. Hugging Face is now building it; watch the build at https://huggingface.co/spaces/{space}")
    print(f"The site itself (share this link): {site_url(space)}")
    print("If this is the first upload: add the secret GROQ_API_KEY in the Space's Settings > Variables and secrets.")


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    group = ap.add_mutually_exclusive_group(required=True)
    group.add_argument("--space", help="the Space to upload to, as name/space or just space (your account is used)")
    group.add_argument("--folder", type=Path, help="only write the files into this folder, to try them with Docker")
    args = ap.parse_args()
    if not website_is_current():
        print("web/src changed since the last build: building the website first...")
        subprocess.run([sys.executable, str(HERE / "build_web.py")], check=True, cwd=HERE)
    files = space_files()
    if args.folder:
        write_folder(args.folder.resolve(), files)
    else:
        upload(args.space, files)


if __name__ == "__main__":
    main()
