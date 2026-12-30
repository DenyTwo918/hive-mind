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

    def test_disk_reserve_during_download_preserves_prefix(self):
        from types import SimpleNamespace
        part = self.cache / 'reserve.part'
        with patch.object(fetch, 'RANGE_SIZE', 4), patch.object(fetch, '_range', return_value=b'abcd'), \
                patch.object(fetch.shutil, 'disk_usage', side_effect=[
                    SimpleNamespace(free=fetch.RESERVE + 4), SimpleNamespace(free=fetch.RESERVE + 3)]):
            with self.assertRaisesRegex(OSError, 'Disk reserve'):
                fetch._parallel('unused', part, 0, 8)
            self.assertEqual(part.read_bytes(), b'abcd')
        with patch.object(fetch, 'RANGE_SIZE', 4), patch.object(fetch, '_range', return_value=b'efgh'), \
                patch.object(fetch.shutil, 'disk_usage', return_value=SimpleNamespace(free=fetch.RESERVE + 4)):
            fetch._parallel('unused', part, part.stat().st_size, 8)
        self.assertEqual(part.read_bytes(), b'abcdefgh')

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

    @patch.object(fetch, "RESERVE", 0)
    @patch.object(fetch, "RANGE_SIZE", 32)
    @patch.object(fetch.time, "sleep")
    def test_parallel_retries_and_resumes_contiguous_prefix(self, sleep):
        import threading
        lock = threading.Lock()
        calls = {}
        fail_later = True

        def ranged(url, headers=None):
            if "/api/models/" in url:
                return self.opener(url)
            start, end = map(int, headers["Range"].removeprefix("bytes=").split("-"))
            with lock:
                calls[start] = calls.get(start, 0) + 1
                attempt = calls[start]
            if start == 0 and attempt == 1:
                raise OSError("transient")
            if start == 64 and fail_later:
                raise OSError("interrupted")
            return Response(self.data[start:end+1], 206, {
                "Content-Range": f"bytes {start}-{end}/{len(self.data)}"})

        # Failure in the first batch leaves two completed ranges on disk.
        with patch.object(fetch, "_open", side_effect=ranged):
            with self.assertRaises(OSError):
                fetch.get("org/model", "model.gguf", self.cache)
            part, = self.cache.glob("*.part")
            self.assertEqual(part.read_bytes(), self.data[:64])
            self.assertEqual(calls[0], 2)
            self.assertEqual(calls[64], 5)
            self.assertEqual(sleep.call_count, 5)
            fail_later = False
            path, _, _, _ = fetch.get("org/model", "model.gguf", self.cache)
        self.assertEqual(path.read_bytes(), self.data)
        self.assertEqual(calls[0], 2)
        self.assertEqual(calls[32], 1)
        self.assertFalse(part.exists())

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
