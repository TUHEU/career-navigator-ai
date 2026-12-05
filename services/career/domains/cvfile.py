# -*- coding: utf-8 -*-
"""Get the text of a CV from a PDF, a DOCX or an image (scan or photo).

* Digital PDF   -> text layer (PyPDF2 / pypdf, or the ``pdftotext`` tool).
* DOCX          -> read from the zip with the standard library.
* Image or scanned PDF -> clean with Pillow, then OCR with the ``tesseract``
  command line tool when it is installed. Without Tesseract the function does
  not fail: it returns an empty text and a warning.

External programs are always called with a fixed argument list (never through
a shell) and with a timeout. The file name is never used in a command.
"""
import io
import os
import re
import shutil
import subprocess
import tempfile
import zipfile
from dataclasses import dataclass, field
from functools import lru_cache
from html import unescape
from typing import Optional

MAX_BYTES = 15 * 1024 * 1024
MIN_TEXT_CHARS = 150          # below this a PDF is treated as a scan
MIN_PLAIN_TEXT = 20           # a .txt shorter than this is not a CV
MIN_STOPWORD_RATIO = 0.02     # real prose is 15-25 % common words; scrambled text is close to 0
_STOPWORDS = frozenset(
    "the and of to in with for a an on at by from as is are was were my our le la les de des du un une et en au aux "
    "pour par sur dans avec sans est sont ou que qui à mon ma mes".split())
TIMEOUT = 90
DOCX_DOCUMENT = "word/document.xml"
ODT_CONTENT = "content.xml"
OLE_MAGIC = b"\xd0\xcf\x11\xe0\xa1\xb1\x1a\xe1"   # legacy Word (.doc)

METHOD_PDF = "pdf_text"
METHOD_DOCX = "docx"
METHOD_DOC = "doc"
METHOD_ODT = "odt"
METHOD_TEXT = "text"
METHOD_HTML = "html"
METHOD_OCR = "ocr"
METHOD_NONE = "none"


@dataclass
class ExtractResult:
    text: str = ""
    method: str = METHOD_NONE
    kind: str = "unknown"
    pages: int = 0
    ocr_confidence: Optional[float] = None      # mean word confidence 0-100, OCR only
    warnings: list = field(default_factory=list)


# ---------------------------------------------------------------- detection
def _looks_like_text(data):
    """True for a plain text file long enough to be a CV (no binary bytes, mostly printable)."""
    if len(data) < MIN_PLAIN_TEXT or b"\x00" in data[:4096]:
        return False
    sample = data[:4096].decode("utf-8", "ignore")
    printable = sum(1 for ch in sample if ch.isprintable() or ch in "\n\r\t")
    return printable / max(len(sample), 1) > 0.95


def detect_kind(data):
    head = data[:2048]
    if b"%PDF" in head[:1024]:
        return "pdf"
    if head.startswith(OLE_MAGIC):
        return "doc"
    if head.startswith(b"PK\x03\x04"):
        try:
            with zipfile.ZipFile(io.BytesIO(data)) as z:
                names = z.namelist()
        except zipfile.BadZipFile:
            return "unknown"
        if DOCX_DOCUMENT in names:
            return "docx"
        return "odt" if ODT_CONTENT in names else "unknown"
    if (head.startswith(b"\x89PNG") or head.startswith(b"\xff\xd8") or head[:4] in (b"II*\x00", b"MM\x00*")
            or head.startswith(b"BM") or head.startswith(b"GIF8")
            or (head[:4] == b"RIFF" and head[8:12] == b"WEBP")):
        return "image"
    if re.match(rb"\s*(<!doctype\s+html|<html)", head, re.IGNORECASE):
        return "html"
    return "text" if _looks_like_text(data) else "unknown"


# --------------------------------------------------------------- subprocess
def _run(cmd, timeout=TIMEOUT):
    return subprocess.run(cmd, stdout=subprocess.PIPE, stderr=subprocess.PIPE,
                          timeout=timeout, check=False, shell=False)


def ocr_available():
    return shutil.which("tesseract") is not None


@lru_cache(maxsize=1)
def _tesseract_langs():
    try:
        out = _run(["tesseract", "--list-langs"], timeout=20).stdout.decode("utf-8", "ignore")
    except Exception:
        return frozenset()
    return frozenset(line.strip() for line in out.splitlines()[1:] if line.strip())


def _pick_langs(wanted):
    have = _tesseract_langs()
    chosen = [lang for lang in wanted if lang in have]
    if not chosen:
        return "eng", ["Tesseract language data %s is missing, using English only" % "+".join(wanted)]
    notes = []
    if len(chosen) < len(wanted):
        notes.append("Missing Tesseract language data: %s" % ", ".join(sorted(set(wanted) - set(chosen))))
    return "+".join(chosen), notes


# ---------------------------------------------------------------------- OCR
def _tsv_word(row):
    """(line key, word, confidence) of a Tesseract TSV row, or None when it is not a word."""
    cols = row.split("\t")
    if len(cols) < 12 or cols[0] != "5" or not cols[11].strip():
        return None
    try:
        conf = float(cols[10])
    except ValueError:
        conf = -1
    return (cols[2], cols[3], cols[4]), cols[11].strip(), conf


def _tsv_to_text(tsv):
    """(text, mean confidence or None) from the TSV output of Tesseract."""
    lines, confs, order = {}, [], []
    for row in tsv.splitlines()[1:]:
        entry = _tsv_word(row)
        if not entry:
            continue
        key, word, conf = entry
        if key not in lines:
            lines[key] = []
            order.append(key)
        lines[key].append(word)
        if conf >= 0:
            confs.append(conf)
    out, last_par = [], None
    for key in order:
        par = key[:2]
        if last_par is not None and par != last_par:
            out.append("")
        out.append(" ".join(lines[key]))
        last_par = par
    return "\n".join(out), (sum(confs) / len(confs) if confs else None)


def _ocr_pil(img, langs):
    """OCR a Pillow image. Returns (text, mean_confidence_or_None)."""
    with tempfile.TemporaryDirectory(prefix="aftcv_") as tmp:
        path = os.path.join(tmp, "page.png")
        img.save(path, "PNG")
        proc = _run(["tesseract", path, "stdout", "-l", langs, "--psm", "3", "tsv"])
    if proc.returncode != 0:
        raise RuntimeError(proc.stderr.decode("utf-8", "ignore")[:200] or "tesseract failed")
    return _tsv_to_text(proc.stdout.decode("utf-8", "ignore"))


def _ocr_images(images, result, ocr_langs, clean):
    from . import imaging              # Pillow is only needed for images and scans
    langs, notes = _pick_langs(ocr_langs)
    result.warnings.extend(notes)
    texts, confs = [], []
    for img in images:
        prepared = imaging.clean_image(img) if clean else imaging.to_grey(img)
        text, conf = _ocr_pil(prepared, langs)
        texts.append(text)
        if conf is not None:
            confs.append(conf)
    result.text = "\n\n".join(t for t in texts if t.strip())
    result.method = METHOD_OCR
    result.ocr_confidence = sum(confs) / len(confs) if confs else None
    result.pages = len(images)


# ---------------------------------------------------------------------- PDF
def _pdf_text_python(data, max_pages):
    reader = None
    try:
        import PyPDF2
        reader_cls = PyPDF2.PdfReader if hasattr(PyPDF2, "PdfReader") else PyPDF2.PdfFileReader
        reader = reader_cls(io.BytesIO(data), strict=False)
    except ImportError:
        try:
            import pypdf
            reader = pypdf.PdfReader(io.BytesIO(data), strict=False)
        except ImportError:
            return None, 0
    try:
        if getattr(reader, "is_encrypted", False) or getattr(reader, "isEncrypted", False):
            reader.decrypt("")
        pages = reader.pages if hasattr(reader, "pages") else [reader.getPage(i) for i in range(reader.getNumPages())]
        total = len(pages)
        chunks = []
        for page in list(pages)[:max_pages]:
            extractor = getattr(page, "extract_text", None) or page.extractText
            chunks.append(extractor() or "")
        return "\n".join(chunks), total
    except Exception:
        return None, 0


def _pdf_text_cli(data, max_pages):
    if not shutil.which("pdftotext"):
        return None
    with tempfile.TemporaryDirectory(prefix="aftcv_") as tmp:
        path = os.path.join(tmp, "cv.pdf")
        with open(path, "wb") as fh:
            fh.write(data)
        proc = _run(["pdftotext", "-layout", "-l", str(max_pages), path, "-"])
    return proc.stdout.decode("utf-8", "ignore") if proc.returncode == 0 else None


def _pdf_to_images(data, max_pages):
    if not shutil.which("pdftoppm"):
        return None
    from PIL import Image
    with tempfile.TemporaryDirectory(prefix="aftcv_") as tmp:
        path = os.path.join(tmp, "cv.pdf")
        with open(path, "wb") as fh:
            fh.write(data)
        proc = _run(["pdftoppm", "-r", "200", "-l", str(max_pages), "-png", path, os.path.join(tmp, "p")])
        if proc.returncode != 0:
            return None
        images = []
        for name in sorted(os.listdir(tmp)):
            if name.startswith("p") and name.endswith(".png"):
                with open(os.path.join(tmp, name), "rb") as fh:
                    img = Image.open(io.BytesIO(fh.read()))
                    img.load()
                    images.append(img)
        return images


def _stopword_ratio(text):
    words = re.findall(r"[^\W\d_]+", text.lower())
    return sum(1 for word in words if word in _STOPWORDS) / len(words) if words else 0.0


def _unreadable(text):
    """Long enough to be a CV but not made of words: the PDF font encoding scrambled the text layer."""
    return len(text.strip()) >= MIN_TEXT_CHARS and _stopword_ratio(text) < MIN_STOPWORD_RATIO


def _better_pdf_text(text, data, max_pages):
    """The text layer read by PyPDF2, or by pdftotext when PyPDF2 got nothing or scrambled text."""
    if text is not None and len(text.strip()) >= MIN_TEXT_CHARS and not _unreadable(text):
        return text
    cli = _pdf_text_cli(data, max_pages)
    if cli is None:
        return text
    if text is None or _unreadable(text) or len(cli.strip()) > len(text.strip()):
        return cli
    return text


def _handle_pdf(data, result, max_pages, use_ocr, ocr_langs, clean):
    text, total = _pdf_text_python(data, max_pages)
    text = _better_pdf_text(text, data, max_pages)
    result.pages = total or result.pages
    scrambled = _unreadable(text or "")
    if text and len(text.strip()) >= MIN_TEXT_CHARS and not scrambled:
        result.text, result.method = text, METHOD_PDF
        return
    # little or no readable text layer: this PDF is a scan, or its fonts scramble the text
    kept = "" if scrambled else (text or "")
    if not use_ocr:
        result.text, result.method = kept, METHOD_PDF
        result.warnings.append("PDF without readable text layer and OCR is disabled")
        return
    if not ocr_available():
        result.text, result.method = kept, METHOD_PDF
        result.warnings.append("Scanned PDF: install tesseract-ocr to read it")
        return
    images = _pdf_to_images(data, max_pages)
    if not images:
        result.text, result.method = (text or ""), METHOD_PDF
        result.warnings.append("Scanned PDF: install poppler-utils (pdftoppm) to read it")
        return
    _ocr_images(images, result, ocr_langs, clean)


# --------------------------------------------------------------------- DOCX
def _handle_docx(data, result):
    with zipfile.ZipFile(io.BytesIO(data)) as z:
        info = z.getinfo(DOCX_DOCUMENT)
        if info.file_size > 20 * 1024 * 1024:
            result.warnings.append("DOCX too large")
            return
        xml = z.read(DOCX_DOCUMENT).decode("utf-8", "ignore")
    paragraphs = []
    for para in re.findall(r"<w:p[ >].*?</w:p>", xml, flags=re.S):
        para = re.sub(r"<w:tab\s*/>", "\t", para)
        para = re.sub(r"<w:(?:br|cr)\s*/?>", "\n", para)
        pieces = re.findall(r"<w:t(?:\s[^>]*)?>(.*?)</w:t>|(\t)|(\n)", para, flags=re.S)
        line = "".join(a or b or c for a, b, c in pieces)
        paragraphs.append(unescape(line))
    result.text = "\n".join(paragraphs)
    result.method = METHOD_DOCX
    result.pages = 1


# ------------------------------------------------- ODT, legacy DOC, plain text
def _handle_odt(data, result):
    with zipfile.ZipFile(io.BytesIO(data)) as z:
        if z.getinfo(ODT_CONTENT).file_size > 20 * 1024 * 1024:
            result.warnings.append("ODT too large")
            return
        xml = z.read(ODT_CONTENT).decode("utf-8", "ignore")
    xml = re.sub(r"<text:tab\s*/>", "\t", xml)
    xml = re.sub(r"<text:line-break\s*/>", "\n", xml)
    xml = re.sub(r"</text:[ph]>", "\n", xml)
    result.text = unescape(re.sub(r"<[^>]+>", "", xml))
    result.method = METHOD_ODT
    result.pages = 1


def _handle_doc(data, result):
    if not shutil.which("antiword"):
        result.warnings.append("Legacy .doc file: install antiword to read it (or save the CV as .docx or PDF)")
        return
    with tempfile.TemporaryDirectory(prefix="aftcv_") as tmp:
        path = os.path.join(tmp, "cv.doc")
        with open(path, "wb") as fh:
            fh.write(data)
        proc = _run(["antiword", "-m", "UTF-8.txt", path])
    if proc.returncode != 0:
        result.warnings.append("Could not read the .doc file")
        return
    result.text = proc.stdout.decode("utf-8", "ignore")
    result.method = METHOD_DOC
    result.pages = 1


def _handle_text(data, result):
    try:
        result.text = data.decode("utf-8-sig")
    except UnicodeDecodeError:
        result.text = data.decode("cp1252", "replace")
    result.method = METHOD_TEXT
    result.pages = 1


def _handle_html(data, result):
    """Text of a web page (never rendered): scripts and styles dropped, blocks turned into lines."""
    try:
        page = data.decode("utf-8")
    except UnicodeDecodeError:
        page = data.decode("cp1252", "replace")
    page = re.sub(r"(?is)<(script|style)\b.*?</\1\s*>", " ", page)
    page = re.sub(r"(?i)</(?:p|div|li|h[1-6]|tr|section|article|header|footer|ul|ol)>|<br\s*/?>", "\n", page)
    text = unescape(re.sub(r"<[^>]+>", " ", page))
    text = re.sub(r"[ \t\r\f\v\u00a0]+", " ", text)
    result.text = re.sub(r"\n\s*\n+", "\n", text).strip()
    result.method = METHOD_HTML
    result.pages = 1


KIND_HANDLERS = {"docx": _handle_docx, "odt": _handle_odt, "doc": _handle_doc, "text": _handle_text,
                 "html": _handle_html}


# --------------------------------------------------------------- entry point
def extract_text(data, max_pages=5, use_ocr=True, ocr_langs=("fra", "eng"),
                 clean_images=True):
    """Return an :class:`ExtractResult` for the given file content."""
    result = ExtractResult()
    if not data:
        result.warnings.append("Empty file")
        return result
    if len(data) > MAX_BYTES:
        result.warnings.append("File larger than %d MB" % (MAX_BYTES // 1024 // 1024))
        return result
    result.kind = detect_kind(data)
    try:
        if result.kind == "pdf":
            _handle_pdf(data, result, max_pages, use_ocr, ocr_langs, clean_images)
        elif result.kind in KIND_HANDLERS:
            KIND_HANDLERS[result.kind](data, result)
        elif result.kind == "image":
            if not use_ocr:
                result.warnings.append("Image file and OCR is disabled")
            elif not ocr_available():
                result.warnings.append("Image file: install tesseract-ocr to read it")
            else:
                from . import imaging
                _ocr_images([imaging.open_image(io.BytesIO(data))], result, ocr_langs, clean_images)
        else:
            result.warnings.append("Unsupported file type (use PDF, DOCX, DOC, ODT, HTML, TXT, PNG or JPEG)")
    except subprocess.TimeoutExpired:
        result.warnings.append("Reading the file took too long")
    except Exception as exc:  # never crash a batch because of one bad file
        result.warnings.append("Could not read the file: %s" % str(exc)[:120])
    result.text = (result.text or "").replace("\x00", "")
    return result
