"""Serve the study on this computer, with byte ranges for seeking in the MP4s."""
import argparse
from functools import partial
from http.server import SimpleHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
import re

DOCS = Path(__file__).resolve().parents[1] / "docs"


class Player(SimpleHTTPRequestHandler):
    def log_message(self, *args):
        pass

    def send_head(self):
        self.range_length = None
        path = Path(self.translate_path(self.path)).resolve()
        if not path.is_relative_to(DOCS):
            self.send_error(403)
            return None
        if path.suffix.lower() != ".mp4" or not path.is_file():
            return super().send_head()
        n = path.stat().st_size
        first, last = 0, n - 1
        request = self.headers.get("Range", "")
        m = re.fullmatch(r"bytes=(\d*)-(\d*)", request)
        if m and any(m.groups()):
            a, b = m.groups()
            if a:
                first = int(a)
                if b:
                    last = min(last, int(b))
            else:
                first = max(0, n - int(b))
            if not 0 <= first <= last:
                self.send_response(416)
                self.send_header("Content-Range", f"bytes */{n}")
                self.end_headers()
                return None
            self.send_response(206)
            self.send_header("Content-Range", f"bytes {first}-{last}/{n}")
        else:
            self.send_response(200)
        self.range_length = last - first + 1
        self.send_header("Accept-Ranges", "bytes")
        self.send_header("Content-Length", str(self.range_length))
        self.send_header("Content-Type", "video/mp4")
        self.end_headers()
        file = path.open("rb")
        file.seek(first)
        return file

    def copyfile(self, source, outputfile):
        try:
            if self.range_length is None:
                return super().copyfile(source, outputfile)
            left = self.range_length
            while left:
                chunk = source.read(min(65536, left))
                if not chunk:
                    break
                outputfile.write(chunk)
                left -= len(chunk)
        except (ConnectionResetError, ConnectionAbortedError, BrokenPipeError):
            pass


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--port", type=int, default=18785)
    port = parser.parse_args().port
    print(f"http://127.0.0.1:{port}/#astra-runs", flush=True)
    ThreadingHTTPServer(("127.0.0.1", port), partial(Player, directory=str(DOCS))).serve_forever()
