"""Public Hugging Face GGUF downloads with verified, owned cache entries."""
from concurrent.futures import ThreadPoolExecutor
import hashlib
import time
import urllib.error
import json
import re
import shutil
import urllib.parse
import urllib.request
import uuid
from pathlib import Path

RESERVE = 5 * 1024**3
CHUNK = 1024 * 1024
RANGE_SIZE = 16 * 1024 * 1024
WORKERS = 4
HEX64 = re.compile(r"[0-9a-f]{64}")
REV = re.compile(r"[0-9a-f]{40}")


def _open(url, headers=None):
    return urllib.request.urlopen(urllib.request.Request(url, headers=headers or {}), timeout=60)


def _metadata(repo, filename):
    if not re.fullmatch(r"[A-Za-z0-9_.-]+(?:/[A-Za-z0-9_.-]+)?", repo) or any(
        p in (".", "..") for p in repo.split("/")
    ):
        raise ValueError("Invalid repository")
    if not filename or any(p in ("", ".", "..") for p in filename.split("/")) or "\\" in filename:
        raise ValueError("Invalid filename")
    with _open("https://huggingface.co/api/models/" + repo + "?blobs=true") as response:
        info = json.load(response)
    revision = info["sha"]
    if not REV.fullmatch(revision):
        raise ValueError("Invalid revision")
    entry = next((s for s in info["siblings"] if s["rfilename"] == filename), None)
    if entry is None or not entry.get("lfs"):
        raise ValueError("Missing LFS metadata")
    lfs = entry["lfs"]
    digest = lfs.get("sha256") or lfs.get("oid", "").removeprefix("sha256:")
    size = lfs["size"]
    if not HEX64.fullmatch(digest) or type(size) is not int or size < 4:
        raise ValueError("Invalid LFS metadata")
    return revision, digest, size


def _hash(path):
    h = hashlib.sha256()
    with path.open("rb") as f:
        for chunk in iter(lambda: f.read(CHUNK), b""):
            h.update(chunk)
    return h.hexdigest()


def _valid(path, digest, size=None):
    if path.is_symlink() or not path.is_file() or (size is not None and path.stat().st_size != size):
        return False
    with path.open("rb") as f:
        if f.read(4) != b"GGUF":
            return False
    return _hash(path) == digest


def _marker(path):
    return path.with_suffix(".owner.json")


def _owned(path, digest, cache):
    try:
        if path.parent.resolve() != cache.resolve() or path.is_symlink():
            return False
        match = re.fullmatch(re.escape(digest) + r"-([0-9a-f]{32})\.gguf", path.name)
        marker = _marker(path)
        if not match or marker.is_symlink() or not marker.is_file():
            return False
        return json.loads(marker.read_text(encoding="utf-8")) == {
            "sha256": digest, "nonce": match.group(1)
        }
    except (OSError, ValueError):
        return False


def _range(url, start, end, size):
    expected = f"bytes {start}-{end}/{size}"
    for attempt in range(5):
        try:
            with _open(url, {"Range": f"bytes={start}-{end}"}) as response:
                if response.status != 206 or response.headers.get("Content-Range") != expected:
                    raise ValueError("Invalid range response")
                data = bytearray()
                while len(data) <= end - start:
                    chunk = response.read(min(CHUNK, end - start + 1 - len(data)))
                    if not chunk:
                        break
                    data.extend(chunk)
                if len(data) != end - start + 1:
                    raise OSError("Incomplete range response")
                return bytes(data)
        except (OSError, EOFError, urllib.error.URLError):
            if attempt == 4:
                raise
            time.sleep(min(2 ** attempt, 8))


def _parallel(url, part, offset, size):
    # Write in order so an interruption leaves a resumable contiguous prefix.
    with part.open("ab" if part.exists() else "xb") as output:
        with ThreadPoolExecutor(max_workers=WORKERS) as pool:
            while offset < size:
                batch = []
                for _ in range(WORKERS):
                    if offset >= size:
                        break
                    end = min(offset + RANGE_SIZE, size) - 1
                    batch.append(pool.submit(_range, url, offset, end, size))
                    offset = end + 1
                for future in batch:
                    block = future.result()
                    if shutil.disk_usage(part.parent).free < RESERVE + len(block):
                        raise OSError("Disk reserve reached, resume this transfer later")
                    output.write(block)
                    output.flush()


def get(repo, filename, cache: Path):
    cache = Path(cache)
    revision, digest, size = _metadata(repo, filename)
    cache.mkdir(parents=True, exist_ok=True)
    # Resume only entries explicitly marked as ours. Unmarked files are never modified.
    path = None
    for marker in sorted(cache.glob(digest + "-*.owner.json")):
        candidate = marker.with_name(marker.name.removesuffix(".owner.json") + ".gguf")
        if _owned(candidate, digest, cache):
            if _valid(candidate, digest, size):
                return candidate, digest, revision, True
            if not candidate.exists():
                partial = candidate.with_suffix(".part")
                if partial.is_file() and not partial.is_symlink() and partial.stat().st_size == size and not _valid(partial, digest, size):
                    continue
                if (not partial.is_symlink() and (not partial.exists() or
                        (partial.is_file() and partial.stat().st_size <= size))):
                    path = candidate
                    break
    if path is None:
        nonce = uuid.uuid4().hex
        path = cache / (digest + "-" + nonce + ".gguf")
        with _marker(path).open("x", encoding="utf-8") as f:
            json.dump({"sha256": digest, "nonce": nonce}, f)
    part = path.with_suffix(".part")
    if part.is_symlink():
        raise ValueError("Unsafe partial file")
    offset = part.stat().st_size if part.exists() else 0
    if offset > size:
        raise ValueError("Partial file exceeds expected size")
    if shutil.disk_usage(cache).free < RESERVE + size - offset:
        raise OSError("Insufficient disk space including 5 GiB reserve")
    if offset < size:
        url = ("https://huggingface.co/" + repo + "/resolve/" + revision + "/"
               + urllib.parse.quote(filename, safe="/"))
        if size >= RANGE_SIZE:
            _parallel(url + "?download=true", part, offset, size)
        else:
            headers = {"Range": f"bytes={offset}-"} if offset else {}
            with _open(url, headers) as response:
                status = response.status
                if offset and status == 206:
                    content_range = response.headers.get("Content-Range", "")
                    if not content_range.startswith(f"bytes {offset}-") or not content_range.endswith(f"/{size}"):
                        raise ValueError("Invalid range response")
                    mode = "ab"
                elif status == 200:
                    offset = 0
                    mode = "wb" if part.exists() else "xb"
                    if shutil.disk_usage(cache).free < RESERVE + size - (part.stat().st_size if part.exists() else 0):
                        raise OSError("Insufficient disk space including 5 GiB reserve")
                else:
                    raise ValueError("Unexpected download status")
                with part.open(mode) as f:
                    while True:
                        chunk = response.read(CHUNK)
                        if not chunk:
                            break
                        if offset + len(chunk) > size:
                            raise ValueError("Download exceeds expected size")
                        if shutil.disk_usage(part.parent).free < RESERVE + len(chunk):
                            raise OSError("Disk reserve reached, resume this transfer later")
                        f.write(chunk)
                        offset += len(chunk)
    if not _valid(part, digest, size):
        raise ValueError("GGUF size, magic or SHA256 mismatch")
    # Exclusive publication avoids replacing any unrelated file.
    import os
    os.link(part, path)
    part.unlink()
    return path, digest, revision, True


def cleanup(path, sha256str, cache):
    path, cache = Path(path), Path(cache)
    if not HEX64.fullmatch(sha256str) or not _owned(path, sha256str, cache):
        return False
    if not _valid(path, sha256str):
        return False
    path.unlink()
    _marker(path).unlink()
    return True
