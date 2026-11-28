import hashlib
import http.server
import threading

import pytest

from speakback import models

GOOD = b"model-bytes" * 100
GOOD_SHA = hashlib.sha256(GOOD).hexdigest()


class Handler(http.server.BaseHTTPRequestHandler):
    def log_message(self, *args):
        pass

    def do_GET(self):
        if self.path == "/good":
            body, declared = GOOD, len(GOOD)
        elif self.path == "/corrupt":
            body, declared = b"x" * len(GOOD), len(GOOD)
        else:
            body, declared = GOOD[:50], len(GOOD)
        self.send_response(200)
        self.send_header("Content-Length", str(declared))
        self.end_headers()
        self.wfile.write(body)


@pytest.fixture
def server():
    httpd = http.server.ThreadingHTTPServer(("127.0.0.1", 0), Handler)
    thread = threading.Thread(target=httpd.serve_forever, daemon=True)
    thread.start()
    yield f"http://127.0.0.1:{httpd.server_address[1]}"
    httpd.shutdown()


def test_verify_matches_hash(tmp_path):
    path = tmp_path / "m.bin"
    path.write_bytes(GOOD)
    assert models.verify(path, GOOD_SHA) is True
    assert models.verify(path, "0" * 64) is False
    assert models.verify(tmp_path / "missing.bin", GOOD_SHA) is False


def test_ensure_model_downloads_and_verifies(tmp_path, server):
    dest = tmp_path / "m.bin"
    assert models.ensure_model(dest, f"{server}/good", GOOD_SHA) == dest
    assert dest.read_bytes() == GOOD
    assert not (tmp_path / "m.bin.part").exists()


def test_corrupt_download_leaves_no_file(tmp_path, server):
    dest = tmp_path / "m.bin"
    with pytest.raises(models.ModelError):
        models.ensure_model(dest, f"{server}/corrupt", GOOD_SHA)
    assert not dest.exists()
    assert not (tmp_path / "m.bin.part").exists()


def test_interrupted_download_leaves_no_file(tmp_path, server):
    dest = tmp_path / "m.bin"
    with pytest.raises(models.ModelError):
        models.ensure_model(dest, f"{server}/cut", GOOD_SHA)
    assert not dest.exists()
    assert not (tmp_path / "m.bin.part").exists()


def test_valid_existing_file_is_not_downloaded_again(tmp_path):
    dest = tmp_path / "m.bin"
    dest.write_bytes(GOOD)
    assert models.ensure_model(dest, "http://127.0.0.1:1/never", GOOD_SHA) == dest


def test_corrupt_existing_file_is_replaced(tmp_path, server):
    dest = tmp_path / "m.bin"
    dest.write_bytes(b"broken")
    models.ensure_model(dest, f"{server}/good", GOOD_SHA)
    assert dest.read_bytes() == GOOD
