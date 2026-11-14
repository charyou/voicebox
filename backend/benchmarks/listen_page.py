"""Shared helpers for probe listening pages (download buttons, rebuilds).

Every audio player gets a download link whose file name says what it is:
``<voice> - <condition> - <instruct, max 15 chars> - <text type>.wav``.

Rebuild the pages of existing runs without re-rendering or re-evaluating::

    backend\\venv\\Scripts\\python.exe -m backend.benchmarks.listen_page backend\\tests\\results\\expressive\\<run> [...]

Browsers ignore download links on pages opened as local files (Chrome opens
the player instead). Serve the results on loopback for real downloads::

    backend\\venv\\Scripts\\python.exe -m backend.benchmarks.listen_page --serve
"""

from __future__ import annotations

import contextlib
import html
import json
import os
import re
import shutil
import sys
from pathlib import Path
from urllib.parse import quote

INSTRUCT_CHARS = 15
_FORBIDDEN = re.compile(r'[\\/:*?"<>|\x00-\x1f]+')

DOWNLOAD_CSS = (
    "a.dl{display:inline-block;margin-top:4px;padding:2px 8px;border:1px solid #888;border-radius:6px;"
    "font-size:12px;text-decoration:none;color:inherit}a.dl:hover{background:#eee}"
)


def _clean(part: object) -> str:
    text = _FORBIDDEN.sub(" ", str(part or "")).strip().rstrip(".")
    return re.sub(r"\s+", " ", text)


def download_name(voice: object, condition: object, instruct: object, text_type: object, ext: str = ".wav") -> str:
    """``voice - condition - instruct(15) - text type.wav``, safe on Windows."""
    short = _clean(instruct)[:INSTRUCT_CHARS].strip() or "neutral"
    parts = [_clean(voice) or "voice", _clean(condition) or "condition", short, _clean(text_type) or "text"]
    return " - ".join(parts) + ext


_run_dir: Path | None = None
_used_names: set[str] = set()


def begin_page(run_dir: Path) -> None:
    """Start a page: named copies go to ``<run>/named/`` (hardlinks where possible)."""
    global _run_dir
    _run_dir = run_dir
    _used_names.clear()


def _named_copy(src: str, filename: str) -> str:
    """Hardlink/copy ``src`` to ``named/<filename>``; returns the relative URL."""
    if _run_dir is None:
        return src
    stem, ext = os.path.splitext(filename)
    candidate, index = filename, 2
    while candidate in _used_names:
        candidate, index = f"{stem} ({index}){ext}", index + 1
    _used_names.add(candidate)
    target = _run_dir / "named" / candidate
    target.parent.mkdir(exist_ok=True)
    if not target.exists():
        try:
            os.link(_run_dir / src, target)
        except OSError:
            shutil.copyfile(_run_dir / src, target)
    return "named/" + quote(candidate) + "?download=1"


def audio_cell(src: str, filename: str) -> str:
    """Player plus a download link that saves under ``filename``.

    The link points at a named copy, so browsers that ignore ``download`` on
    local ``file://`` pages still save the file under a meaningful name.
    """
    src_attr = html.escape(src, quote=True)
    href = html.escape(_named_copy(src, filename), quote=True)
    return (
        f"<audio controls preload=none src='{src_attr}'></audio><br>"
        f"<a class=dl href='{href}' download='{html.escape(filename, quote=True)}' "
        f"title='{html.escape(filename, quote=True)}'>&#11015; Download</a>"
    )


RESULTS_ROOT = Path(__file__).resolve().parents[1] / "tests" / "results" / "expressive"
DEFAULT_PORT = 8765

FILE_HINT = (
    "<div id=file-hint style='display:none;margin:0 0 16px;padding:10px 12px;border:1px solid #c90;"
    "border-radius:8px;background:#fff8e1;color:#5a4300'>Opened as a local file: the browser will play instead "
    "of downloading. Start the local viewer with <code>backend\\venv\\Scripts\\python.exe -m "
    "backend.benchmarks.listen_page --serve</code>, or take the files from this run's <code>named</code> folder.</div>"
    "<script>if(location.protocol==='file:')document.getElementById('file-hint').style.display='block'</script>"
)


def write_page(run_dir: Path, parts: list[str]) -> None:
    """Write ``listen.html`` (with the local-file hint) and refresh the run index."""
    page = "\n".join(parts)
    marker = page.find("<h1>")
    page = page[:marker] + FILE_HINT + page[marker:] if marker >= 0 else FILE_HINT + page
    (run_dir / "listen.html").write_text(page, encoding="utf-8")
    write_index(run_dir.parent)


def write_index(root: Path = RESULTS_ROOT) -> None:
    runs = sorted((p for p in root.iterdir() if (p / "listen.html").exists()), key=lambda p: p.name, reverse=True)
    items = "".join(f"<li><a href='{quote(p.name)}/listen.html'>{html.escape(p.name)}</a></li>" for p in runs)
    (root / "index.html").write_text(
        "<!doctype html><meta charset=utf-8><title>Probe listening pages</title>"
        "<style>body{font:15px system-ui;margin:32px}li{margin:6px 0}</style>"
        f"<h1>Probe listening pages</h1>{FILE_HINT}<ul>{items}</ul>",
        encoding="utf-8",
    )


def serve(root: Path = RESULTS_ROOT, port: int = DEFAULT_PORT, open_browser: bool = True) -> None:
    """Loopback-only static server; ``?download=1`` responses are attachments."""
    import functools
    import webbrowser
    from http.server import SimpleHTTPRequestHandler, ThreadingHTTPServer
    from urllib.parse import unquote, urlsplit

    class Handler(SimpleHTTPRequestHandler):
        def end_headers(self) -> None:
            parts = urlsplit(self.path)
            if "download=1" in parts.query:
                name = unquote(parts.path.rsplit("/", 1)[-1])
                ascii_name = name.encode("ascii", "replace").decode().replace('"', "'")
                self.send_header("Content-Disposition", f"attachment; filename=\"{ascii_name}\"; filename*=UTF-8''{quote(name)}")
            super().end_headers()

        def log_message(self, *_args) -> None:
            return

    write_index(root)
    handler = functools.partial(Handler, directory=str(root))
    try:
        server = ThreadingHTTPServer(("127.0.0.1", port), handler)
    except OSError:
        server = ThreadingHTTPServer(("127.0.0.1", 0), handler)
    url = f"http://127.0.0.1:{server.server_address[1]}/index.html"
    print(f"Serving {root} at {url} (loopback only, Ctrl+C to stop)", flush=True)
    if open_browser:
        webbrowser.open(url)
    with contextlib.suppress(KeyboardInterrupt):
        server.serve_forever()


def rebuild(run_dir: Path) -> str:
    """Regenerate ``listen.html`` for any known probe run type."""
    begin_page(run_dir)
    if (run_dir / "blend.json").exists():
        from .expressive_clone_probe import write_blend_page

        write_blend_page(run_dir, json.loads((run_dir / "blend.json").read_text(encoding="utf-8"))["records"])
        return "blend"
    source = run_dir / "records.eval.json"
    if not source.exists():
        source = run_dir / "records.json"
    records = json.loads(source.read_text(encoding="utf-8"))
    first = records[0] if records else {}
    if "speaker" in first and "instruct_key" in first:
        from .accent_probe import write_listening_page

        write_listening_page(run_dir, records)
        return "accent"
    if "take" in first and "mode" in first:
        from .voice_design_probe import write_listening_page

        write_listening_page(run_dir, records)
        return "voice_design"
    from .expressive_clone_probe import _write_listening_page

    _write_listening_page(run_dir, records)
    return "expressive"


def main() -> None:
    arguments = sys.argv[1:]
    if "--serve" in arguments:
        port = int(arguments[arguments.index("--port") + 1]) if "--port" in arguments else DEFAULT_PORT
        serve(port=port, open_browser="--no-browser" not in arguments)
        return
    for argument in arguments:
        print(argument, rebuild(Path(argument)))


if __name__ == "__main__":
    main()
