"""Download only the case index and measured traces at a fixed RCAEval revision."""

import hashlib
import time
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

import requests

ROOT = Path(__file__).resolve().parents[2]
DATA = ROOT / "data/revision/rca"
REV = "8b6c06a7a15bcecdbf70b611a13b789c5925dc17"
REPO = "datasets/phamquiluan/RCAEval"


def sha256(path):
    with path.open("rb") as f:
        return hashlib.file_digest(f, "sha256").hexdigest()


def download(item):
    name, digest = item
    path = DATA / name
    if path.exists() and sha256(path) == digest:
        return
    path.parent.mkdir(exist_ok=True, parents=True)
    tmp = path.with_suffix(".part")
    for attempt in range(5):
        try:
            url = f"https://huggingface.co/{REPO}/resolve/{REV}/{name}"
            with requests.get(url, stream=True, timeout=90) as r, tmp.open("wb") as out:
                r.raise_for_status()
                for chunk in r.iter_content(256 * 1024):
                    out.write(chunk)
            if sha256(tmp) != digest:
                raise ValueError(f"checksum mismatch on {name}")
            tmp.replace(path)
            return
        except (requests.RequestException, ValueError):
            if attempt == 4:
                raise
            time.sleep(2 ** (attempt + 1))


if __name__ == "__main__":
    url = f"https://huggingface.co/api/{REPO}/tree/{REV}?recursive=true"
    files = {}
    while url:
        r = requests.get(url, timeout=45)
        r.raise_for_status()
        for f in r.json():
            if f["path"] == "cases.parquet" or f["path"].endswith("/traces.parquet"):
                files[f["path"]] = f["lfs"]["oid"]
        url = r.links.get("next", {}).get("url")
    assert len(files) == 241
    DATA.mkdir(parents=True, exist_ok=True)
    (DATA / "SHA256SUMS").write_text("".join(f"{h}  {p}\n" for p, h in sorted(files.items())))
    with ThreadPoolExecutor(4) as pool:
        for i, _ in enumerate(pool.map(download, sorted(files.items())), 1):
            if i % 10 == 0 or i == len(files):
                print(i, "of", len(files), "files verified", flush=True)
