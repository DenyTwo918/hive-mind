import hashlib
import io
import json
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

import fetch


class Response(io.BytesIO):
    def __init__(self, data, status=200, headers=None):
        super().__init__(data)
        self.status = status
        self.headers = headers or {}


class FetchTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.cache = Path(self.temp.name)
        self.data = b"GGUF" + b"example model data" * 10
        self.sha = hashlib.sha256(self.data).hexdigest()
        self.rev = "a" * 40
        self.meta = {"sha": self.rev, "siblings": [{"rfilename": "model.gguf",
                     "lfs": {"sha256": self.sha, "size": len(self.data)}}]}

    def opener(self, url, headers=None):
        if "/api/models/" in url:
            return Response(json.dumps(self.meta).encode())
        self.assertIn("/resolve/" + self.rev + "/", url)
        if headers:
            start = int(headers["Range"].split("=")[1].split("-")[0])
            return Response(self.data[start:], 206, {
                "Content-Range": f"bytes {start}-{len(self.data)-1}/{len(self.data)}"})
        return Response(self.data)

    @patch.object(fetch, "RESERVE", 0)
    def test_download_reuse_cleanup(self):
        unrelated = self.cache / "unrelated.gguf"
        unrelated.write_bytes(self.data)
        with patch.object(fetch, "_open", side_effect=self.opener):
            path, sha, rev, owned = fetch.get("org/model", "model.gguf", self.cache)
            self.assertEqual((sha, rev, owned), (self.sha, self.rev, True))
            self.assertEqual(path.read_bytes(), self.data)
            self.assertEqual(fetch.get("org/model", "model.gguf", self.cache)[0], path)
        self.assertFalse(fetch.cleanup(unrelated, sha, self.cache))
        self.assertTrue(fetch.cleanup(path, sha, self.cache))
        self.assertTrue(unrelated.exists())

    @patch.object(fetch, "RESERVE", 0)
    def test_resume(self):
        nonce = "b" * 32
        path = self.cache / f"{self.sha}-{nonce}.gguf"
        fetch._marker(path).write_text(json.dumps({"sha256": self.sha, "nonce": nonce}))
        path.with_suffix(".part").write_bytes(self.data[:12])
        with patch.object(fetch, "_open", side_effect=self.opener) as opening:
            result = fetch.get("org/model", "model.gguf", self.cache)
        self.assertEqual(result[0], path)
        self.assertEqual(opening.call_args.args[1], {"Range": "bytes=12-"})
        self.assertEqual(path.read_bytes(), self.data)

    @patch.object(fetch, "RESERVE", 0)
    def test_bad_content_never_published(self):
        def bad(url, headers=None):
            return self.opener(url, headers) if "/api/models/" in url else Response(b"X" * len(self.data))
        with patch.object(fetch, "_open", side_effect=bad):
            with self.assertRaises(ValueError):
                fetch.get("org/model", "model.gguf", self.cache)
        self.assertEqual(list(self.cache.glob("*.gguf")), [])

    @patch.object(fetch, "RESERVE", 0)
    @patch.object(fetch, "RANGE_SIZE", 32)
    def test_parallel_ranges_and_resume(self):
        def ranged(url, headers=None):
            if "/api/models/" in url:
                return self.opener(url)
            self.assertTrue(url.endswith("?download=true"))
            start, end = map(int, headers["Range"].removeprefix("bytes=").split("-"))
            return Response(self.data[start:end+1], 206, {
                "Content-Range": f"bytes {start}-{end}/{len(self.data)}"})
        nonce = "c" * 32
        path = self.cache / f"{self.sha}-{nonce}.gguf"
        fetch._marker(path).write_text(json.dumps({"sha256": self.sha, "nonce": nonce}))
        path.with_suffix(".part").write_bytes(self.data[:13])
        with patch.object(fetch, "_open", side_effect=ranged):
            self.assertEqual(fetch.get("org/model", "model.gguf", self.cache)[0], path)
        self.assertEqual(path.read_bytes(), self.data)

    @patch.object(fetch, "RESERVE", 0)
    @patch.object(fetch, "RANGE_SIZE", 32)
    def test_parallel_rejects_wrong_range(self):
        def wrong(url, headers=None):
            if "/api/models/" in url:
                return self.opener(url)
            return Response(self.data, 206, {"Content-Range": "bytes 0-1/2"})
        with patch.object(fetch, "_open", side_effect=wrong):
            with self.assertRaises(ValueError):
                fetch.get("org/model", "model.gguf", self.cache)
        self.assertEqual(list(self.cache.glob("*.gguf")), [])

    def test_reserve_and_invalid_metadata(self):
        with patch.object(fetch, "_open", side_effect=self.opener), patch.object(fetch, "RESERVE", 10**30):
            with self.assertRaises(OSError):
                fetch.get("org/model", "model.gguf", self.cache)
        self.meta["sha"] = "main"
        with patch.object(fetch, "_open", side_effect=self.opener):
            with self.assertRaises(ValueError):
                fetch.get("org/model", "model.gguf", self.cache)

    @patch.object(fetch, "RESERVE", 0)
    def test_modified_owned_file_not_deleted(self):
        with patch.object(fetch, "_open", side_effect=self.opener):
            path, sha, _, _ = fetch.get("org/model", "model.gguf", self.cache)
        path.write_bytes(b"GGUF changed")
        self.assertFalse(fetch.cleanup(path, sha, self.cache))
        self.assertTrue(path.exists())


if __name__ == "__main__":
    unittest.main()
