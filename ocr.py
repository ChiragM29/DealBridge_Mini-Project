"""Reading a quotation from a file (B6): the text layer of a digital PDF, or OCR for a scan or a photo.

Every route ends in the same thing, a list of text lines in reading order, so the quote reader does not care how the
quotation arrived. OCR returns separate boxes of text; they are straightened (a scan is never quite level), then boxes on
the same row are joined into one line, with a wider gap kept between table columns.

  digital PDF  : the text is read straight out of the file with PyMuPDF; no OCR, so it is exact.
  scan / photo : RapidOCR runs the PP-OCR models (the system PaddleOCR is built on) through ONNX Runtime, on the CPU. PaddleOCR itself
                 can be used instead (engine "paddle"): it needs its own Python environment, see PADDLE_PYTHON and ocr_paddle_worker.py.
  scanned PDF  : its pages are drawn as pictures and read like any other scan.

A line RapidOCR is unsure of is read a second time on its own (see _reread_weak), and a line that stays unsure is listed in
Reading.unsure so the page can ask a person to check it on the quotation.
"""
import io
import json
import math
import os
import subprocess
import tempfile
import threading
import time
from dataclasses import dataclass
from functools import lru_cache
from pathlib import Path

import numpy as np
from PIL import Image, ImageOps

import fullspeed

IMAGE_TYPES = {".png", ".jpg", ".jpeg", ".bmp", ".tif", ".tiff", ".webp"}
MIN_TEXT_CHARS = 40  # a PDF with less text than this is treated as a scan
RENDER_DPI = 150  # for the pages of a scanned PDF
MAX_SCANNED_PAGES = 5  # a scanned PDF is read page by page with OCR, which takes seconds a page: only the first few are read
MIN_OCR_HEIGHT = 1600  # smaller pictures are enlarged to about this many pixels tall before reading
LINE_TOLERANCE = 0.6  # two boxes are on one row when their centres differ by less than this many box heights
PADDLE_PYTHON = os.getenv("PADDLE_OCR_PYTHON", r"C:\dbocr\Scripts\python.exe")  # a Python that has paddlepaddle and paddleocr installed
KEEP_FROM = 0.5  # text RapidOCR reads with less confidence than this is left out (the engine's own default cut-off)
REREAD_BELOW = 0.9  # a line read with less confidence than this is read again on its own
UNSURE_BELOW = 0.8  # a line kept with less confidence than this is listed for a person to check
_RAPID_LOCK = threading.Lock()  # RapidOCR keeps the last call's settings (detect or not), so one call at a time


@dataclass(frozen=True)
class Box:
    text: str
    x0: float
    y0: float
    x1: float
    y1: float
    score: float = 1.0

    @property
    def height(self) -> float:
        return max(self.y1 - self.y0, 1.0)

    @property
    def centre_y(self) -> float:
        return (self.y0 + self.y1) / 2


@dataclass(frozen=True)
class Reading:
    lines: tuple  # text lines in reading order
    method: str  # "pdf text" or "ocr"
    seconds: float
    pages: int
    engine: str = ""
    confidence: float | None = None  # mean OCR confidence, None for a digital PDF
    unsure: tuple = ()  # lines OCR read with low confidence: a person should check them on the quotation


# ---------------------------------------------------------------------------------------------- grouping boxes

def group_lines(boxes: list[Box]) -> list[str]:
    """Join boxes that sit on the same row into one line, top to bottom; a wide gap between boxes becomes two spaces."""
    return [_join(row) for row in group_rows(boxes)]


def group_rows(boxes: list[Box]) -> list[list[Box]]:
    """The boxes of each row, rows top to bottom and boxes left to right."""
    boxes = [b for b in boxes if b.text.strip()]
    if not boxes:
        return []
    tolerance = LINE_TOLERANCE * float(np.median([b.height for b in boxes]))
    rows: list[list[Box]] = []
    for box in sorted(boxes, key=lambda b: b.centre_y):
        mean = [sum(b.centre_y for b in row) / len(row) for row in rows[-2:]]
        placed = False
        for offset, row_mean in enumerate(mean):  # the last two rows: a skewed table can interleave neighbours
            row = rows[len(rows) - len(mean) + offset]
            if abs(box.centre_y - row_mean) <= tolerance and not any(_overlap(box, other) for other in row):
                row.append(box)
                placed = True
                break
        if not placed:
            rows.append([box])
    rows = sorted(rows, key=lambda r: sum(b.centre_y for b in r) / len(r))
    for row in rows:
        row.sort(key=lambda b: b.x0)
    return rows


def _join(row: list[Box]) -> str:
    text = row[0].text.strip()
    for left, right in zip(row, row[1:]):
        text += ("  " if right.x0 - left.x1 > 0.9 * np.median([left.height, right.height]) else " ") + right.text.strip()
    return text


def _overlap(a: Box, b: Box) -> bool:
    """True when two boxes share much of their width: they are above each other, so they are different rows."""
    shared = min(a.x1, b.x1) - max(a.x0, b.x0)
    return shared > 0.3 * min(a.x1 - a.x0, b.x1 - b.x0)


# ---------------------------------------------------------------------------------------------- digital PDFs

def pdf_pages(source) -> list[list[Box]]:
    """Text boxes for every page of a PDF (a path or its bytes), read from the text layer."""
    import pymupdf
    doc = pymupdf.open(stream=source, filetype="pdf") if isinstance(source, (bytes, bytearray)) else pymupdf.open(str(source))
    with doc:
        pages = []
        for page in doc:
            boxes = []
            for block in page.get_text("dict")["blocks"]:
                for line in block.get("lines", []):
                    text = "".join(span["text"] for span in line["spans"]).strip()
                    if text:
                        x0, y0, x1, y1 = line["bbox"]
                        boxes.append(Box(text, x0, y0, x1, y1))
            pages.append(boxes)
        return pages


def upright(image: Image.Image) -> Image.Image:
    """A picture as the person sees it on the screen. A phone stores a photo the way its camera was held and notes in the file
    (EXIF orientation) how to turn it; a browser turns it, so the reader must too, or it reads the page on its side. A see-through
    background (a PNG exported from a document) is put on white paper: converted directly it turns black, under black text."""
    image = ImageOps.exif_transpose(image)
    if image.mode in ("RGBA", "LA", "PA") or (image.mode == "P" and "transparency" in image.info):
        image = Image.alpha_composite(Image.new("RGBA", image.size, "white"), image.convert("RGBA"))
    return image.convert("RGB")


def pdf_images(source, dpi: int = RENDER_DPI) -> list[Image.Image]:
    import pymupdf
    doc = pymupdf.open(stream=source, filetype="pdf") if isinstance(source, (bytes, bytearray)) else pymupdf.open(str(source))
    with doc:
        return [Image.open(io.BytesIO(page.get_pixmap(dpi=dpi).tobytes("png"))).convert("RGB") for page in list(doc)[:MAX_SCANNED_PAGES]]


# ---------------------------------------------------------------------------------------------- OCR

@lru_cache(maxsize=1)
def _rapid_engine():
    import logging
    fullspeed.keep_full_speed()  # throttled by Windows, one scan took 15 to 25 seconds instead of about 2 (see fullspeed.py)
    logging.getLogger("RapidOCR").setLevel(logging.ERROR)
    from rapidocr import RapidOCR
    return RapidOCR()


def ocr_available() -> bool:
    try:
        import rapidocr  # noqa: F401
        return True
    except ImportError:
        return False


class _PaddleWorker:
    """PaddleOCR running in another process (loading its models takes seconds, so it is started once and reused)."""

    def __init__(self):
        script = Path(__file__).with_name("ocr_paddle_worker.py")
        self.process = subprocess.Popen([PADDLE_PYTHON, str(script)], stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL,
                                        text=True, encoding="utf8")
        for _ in range(200):  # the models may print progress lines before they are ready
            line = self.process.stdout.readline()
            if line.strip() == "ready":
                return
            if not line:
                break
        raise RuntimeError("PaddleOCR did not start; check PADDLE_OCR_PYTHON")

    def read(self, image_path: str) -> dict:
        self.process.stdin.write(image_path + "\n")
        self.process.stdin.flush()
        for _ in range(200):
            line = self.process.stdout.readline()
            if line.startswith("{"):
                return json.loads(line)
            if not line:
                break
        raise RuntimeError("PaddleOCR stopped while reading a picture")


@lru_cache(maxsize=1)
def _paddle_worker() -> _PaddleWorker:
    return _PaddleWorker()


def paddle_available() -> bool:
    return Path(PADDLE_PYTHON).exists()


def ocr_boxes(image: Image.Image, enlarge: bool = True, engine: str | None = None) -> tuple[list[Box], float | None]:
    """Run OCR on a picture. Returns straightened boxes and the mean confidence. engine: "rapidocr" (default) or "paddle";
    the environment variable DEALBRIDGE_OCR_ENGINE sets the default."""
    engine = engine or os.getenv("DEALBRIDGE_OCR_ENGINE", "rapidocr")
    image = image.convert("RGB")
    scale = 1.0
    if enlarge and image.height < MIN_OCR_HEIGHT:
        scale = MIN_OCR_HEIGHT / image.height
        image = image.resize((round(image.width * scale), MIN_OCR_HEIGHT), Image.LANCZOS)
    if engine == "paddle":
        with tempfile.TemporaryDirectory() as tmp:
            file = str(Path(tmp) / "page.png")
            image.save(file)
            found = _paddle_worker().read(file)
        texts, scores, boxes = found["texts"], found["scores"], found["polys"]
    elif engine == "rapidocr":
        with _RAPID_LOCK:  # every line, however unsure (text_score 0): the unsure ones are read again on their own just below
            result = _rapid_engine()(np.asarray(image)[:, :, ::-1], use_det=True, use_cls=True, use_rec=True, text_score=0.0)  # BGR
        texts, scores, boxes = (list(result.txts), [float(s) for s in result.scores], list(result.boxes)) if result.boxes is not None else ([], [], [])
        texts, scores = _reread_weak(image, boxes, texts, scores)
        kept = [i for i, s in enumerate(scores) if s >= KEEP_FROM and texts[i].strip()]
        texts, scores, boxes = [texts[i] for i in kept], [scores[i] for i in kept], [boxes[i] for i in kept]
    else:
        raise ValueError("engine must be 'rapidocr' or 'paddle'")
    if not len(boxes):
        return [], None
    polygons = [np.asarray(p, dtype=float) / scale for p in boxes]
    return _straighten(polygons, texts, scores), float(np.mean(scores))


def _recognise(crop: Image.Image) -> tuple[str, float]:
    """RapidOCR's recogniser alone (no box detection) on a picture of one line of text."""
    with _RAPID_LOCK:
        out = _rapid_engine()(np.asarray(crop.convert("RGB"))[:, :, ::-1], use_det=False, use_cls=False, use_rec=True, text_score=0.0)
    txts = getattr(out, "txts", None)
    return (str(txts[0]), float(out.scores[0])) if txts else ("", 0.0)


def _line_crops(image: Image.Image, polygon) -> list[Image.Image]:
    """The line inside a detected box, cut out and straightened: with a tenth taken off its top and bottom (a box reaches a little
    into the lines above and below), as detected, and the trimmed one at twice the size."""
    tl, tr, br, bl = (np.asarray(p, dtype=float) for p in polygon)  # RapidOCR gives the corners clockwise from the top left
    crops = []
    for trim in (0.1, 0.0):
        a, d = tl + trim * (bl - tl), bl - trim * (bl - tl)
        b, c = tr + trim * (br - tr), br - trim * (br - tr)
        width = int(max(round(max(np.linalg.norm(b - a), np.linalg.norm(c - d))), 8))
        height = int(max(round(max(np.linalg.norm(d - a), np.linalg.norm(c - b))), 8))
        quad = tuple(float(v) for v in (*a, *d, *c, *b))  # upper left, lower left, lower right, upper right
        crops.append(image.transform((width, height), Image.Transform.QUAD, quad, Image.Resampling.BICUBIC, fillcolor="white"))
    crops.append(crops[0].resize((crops[0].width * 2, crops[0].height * 2), Image.Resampling.LANCZOS))
    return crops


def _reread_weak(image: Image.Image, polygons: list, texts: list[str], scores: list[float]) -> tuple[list[str], list[float]]:
    """Read each unsure line again on its own. On the whole page the recogniser also sees slivers of the lines above and below,
    which can turn a clear line into nonsense: a clean scan gave "Deli s e es e r e  rt0." (confidence 0.65) for "Delivery and
    freight are charged separately at Rs 4,100.", which it reads right (1.00) on its own. A new reading is used only when the
    recogniser is surer of it, and a line the page reading would have left out (below KEEP_FROM) comes back only when it is now
    read with confidence (REREAD_BELOW or more)."""
    texts, scores = list(texts), list(scores)
    for i, polygon in enumerate(polygons):
        if scores[i] >= REREAD_BELOW:
            continue
        best = (texts[i], scores[i])
        for crop in _line_crops(image, polygon):
            found = _recognise(crop)
            if found[1] > best[1] and found[0].strip():
                best = found
        if best[1] > scores[i] and (scores[i] >= KEEP_FROM or best[1] >= REREAD_BELOW):
            texts[i], scores[i] = best
    return texts, scores


def skew_angle(polygons: list[np.ndarray]) -> float:
    """How far the text is tilted, in radians (positive: the right end of a line is lower), from the long boxes."""
    angles, weights = [], []
    for p in polygons:
        dx, dy = p[1] - p[0]
        width, height = math.hypot(dx, dy), math.hypot(*(p[3] - p[0]))
        if width > 3 * height:
            angles.append(math.atan2(dy, dx))
            weights.append(width)
    if not angles:
        return 0.0
    order = np.argsort(angles)
    cumulative = np.cumsum(np.asarray(weights)[order])
    return float(np.asarray(angles)[order][np.searchsorted(cumulative, cumulative[-1] / 2)])  # weighted median


def _straighten(polygons: list[np.ndarray], texts: list[str], scores: list[float]) -> list[Box]:
    theta = skew_angle(polygons)
    cos, sin = math.cos(theta), math.sin(theta)
    boxes = []
    for p, text, score in zip(polygons, texts, scores):
        x = p[:, 0] * cos + p[:, 1] * sin
        y = -p[:, 0] * sin + p[:, 1] * cos
        boxes.append(Box(text, float(x.min()), float(y.min()), float(x.max()), float(y.max()), score))
    return boxes


# ---------------------------------------------------------------------------------------------- one entry point

def engine_name(engine: str | None = None) -> str:
    return "PaddleOCR" if (engine or os.getenv("DEALBRIDGE_OCR_ENGINE", "rapidocr")) == "paddle" else "RapidOCR (PP-OCR on ONNX Runtime)"


def read_lines(source, name: str = "", engine: str | None = None) -> Reading:
    """Read a quotation. source: a file path, or the bytes of an uploaded file (then name tells the type).
    engine: "rapidocr" or "paddle" for a scan; the default is DEALBRIDGE_OCR_ENGINE, or rapidocr."""
    start = time.time()
    if isinstance(source, (str, Path, os.PathLike)):
        name = name or str(source)
        data = Path(source).read_bytes()
    else:
        data = bytes(source)
    suffix = Path(name).suffix.lower()
    if suffix == ".pdf":
        pages = pdf_pages(data)
        if sum(len(b.text) for page in pages for b in page) >= MIN_TEXT_CHARS:
            lines = [line for page in pages for line in group_lines(page)]
            return Reading(tuple(lines), "pdf text", time.time() - start, len(pages))
        images = pdf_images(data)
    elif suffix in IMAGE_TYPES:
        images = [upright(Image.open(io.BytesIO(data)))]
    elif suffix in (".txt", ".text", ""):
        return Reading(tuple(ln for ln in data.decode("utf8", "replace").splitlines() if ln.strip()), "text", time.time() - start, 1)
    else:
        raise ValueError(f"cannot read a {suffix or 'file without a type'} quotation; use a PDF, a picture or plain text")
    if (engine or os.getenv("DEALBRIDGE_OCR_ENGINE", "rapidocr")) == "paddle":
        if not paddle_available():
            raise RuntimeError(f"PaddleOCR is not set up: there is no Python at {PADDLE_PYTHON} (see README, Step 9).")
    elif not ocr_available():
        raise RuntimeError("This looks like a scan, and the OCR tools are not installed (pip install rapidocr).")
    lines, unsure, confidences = [], [], []
    for image in images:
        boxes, confidence = ocr_boxes(image, engine=engine)
        for row in group_rows(boxes):
            lines.append(_join(row))
            if min(b.score for b in row) < UNSURE_BELOW:
                unsure.append(lines[-1])
        if confidence is not None:
            confidences.append(confidence)
    return Reading(tuple(lines), "ocr", time.time() - start, len(images), engine_name(engine),
                   float(np.mean(confidences)) if confidences else None, tuple(unsure))
