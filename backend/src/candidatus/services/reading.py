"""Taking the text out of a resume file. Files are untrusted: nothing in them is ever run."""

import io
import re
import zipfile
from collections.abc import Iterator
from dataclasses import dataclass
from pathlib import Path
from threading import Lock
from xml.etree.ElementTree import Element

import pypdfium2 as pdfium
import tesserocr
from defusedxml.ElementTree import fromstring
from PIL import Image, ImageOps, UnidentifiedImageError

from candidatus.config import get_settings
from candidatus.enums import TextMethod
from candidatus.errors import AppError, NotFoundError

PDF = "application/pdf"
DOCX = "application/vnd.openxmlformats-officedocument.wordprocessingml.document"
TXT = "text/plain"
PNG = "image/png"
JPEG = "image/jpeg"

_TESSDATA = str(Path(__file__).resolve().parents[1] / "tessdata")
_MIN_PAGE_LETTERS = 60  # Fewer than this on a PDF page means the page is probably a picture.
_OCR_DPI = 300
_MAX_IMAGE_SIDE = 5000
_VIEW_WIDTH = 1100
_MAX_XML_BYTES = 40_000_000
_WORD = "{http://schemas.openxmlformats.org/wordprocessingml/2006/main}"
# PDFium can do only one thing at a time; the worker and the pages share it.
_PDFIUM = Lock()
_FALLBACK = "{http://schemas.openxmlformats.org/markup-compatibility/2006}Fallback"


@dataclass(frozen=True)
class Reading:
    """The text of a file, page by page."""

    pages: list[str]
    method: TextMethod


def detect(filename: str, content: bytes) -> str:
    """Work out a file's type from its contents, not its name.

    Args:
        filename: The name it was uploaded with; only used to recognise plain text.
        content: The whole file.

    Returns:
        The media type.

    Raises:
        AppError: If resumes cannot be read from this kind of file.
    """
    if b"%PDF-" in content[:1024]:
        return PDF
    if content.startswith(b"\x89PNG\r\n\x1a\n"):
        return PNG
    if content.startswith(b"\xff\xd8\xff"):
        return JPEG
    if content.startswith(b"PK"):
        try:
            with zipfile.ZipFile(io.BytesIO(content)) as archive:
                if "word/document.xml" in archive.namelist():
                    return DOCX
        except zipfile.BadZipFile as error:
            raise AppError("This file is damaged. Try saving it again.") from error
    # UTF-16 text is full of zero bytes; in anything else they mean it is not text.
    is_text = content.startswith(b"\xff\xfe") or b"\0" not in content
    if filename.lower().endswith(".txt") and is_text:
        return TXT
    if content.startswith(b"\xd0\xcf\x11\xe0") or content.startswith(b"{\\rtf"):
        raise AppError("Older Word and RTF files are not supported. Save it as DOCX or PDF first.")
    raise AppError("Choose a PDF, Word (DOCX), TXT, JPG or PNG file.")


def read(mime_type: str, content: bytes) -> Reading:
    """Take the text out of a file, using OCR for pages that are pictures.

    Args:
        mime_type: What :func:`detect` returned.
        content: The whole file.

    Returns:
        The text of each page.

    Raises:
        AppError: If the file cannot be opened or holds no text.
    """
    if mime_type == PDF:
        result = _read_pdf(content)
    elif mime_type == DOCX:
        result = Reading([_read_docx(content)], TextMethod.EMBEDDED)
    elif mime_type == TXT:
        result = Reading(_decode(content).split("\f"), TextMethod.EMBEDDED)
    else:
        result = Reading([_read_image(content)], TextMethod.OCR)
    pages = [_clean(page) for page in result.pages]
    if not any(pages):
        raise AppError("No text could be found in this file, even with OCR.")
    return Reading(pages, result.method)


def _clean(text: str) -> str:
    """Drop control characters, which PostgreSQL refuses, and tidy the spacing."""
    text = re.sub(r"\r\n?", "\n", text)
    # PDFs mark a word split over two lines with U+FFFE or a soft hyphen.
    text = re.sub(r"[\ufffe\u00ad]\n?", "", text)
    text = re.sub(r"[^\S\n]+", " ", re.sub(r"[\x00-\x08\x0b-\x1f\x7f]", " ", text))
    return "\n".join(line.strip() for line in text.split("\n") if line.strip())


def _decode(content: bytes) -> str:
    """Decode a text file."""
    if content.startswith(b"\xff\xfe"):
        return content.decode("utf-16", errors="replace")
    try:
        return content.decode("utf-8-sig")
    except UnicodeDecodeError:
        return content.decode("cp1252", errors="replace")


def _open_pdf(content: bytes) -> pdfium.PdfDocument:
    """Open a PDF, explaining what is wrong when that fails."""
    try:
        return pdfium.PdfDocument(content)
    except pdfium.PdfiumError as error:
        locked = "password" in str(error).lower()
        raise AppError(
            "This PDF needs a password. Save a copy without one."
            if locked
            else "This PDF is damaged and cannot be opened."
        ) from error


def picture_of_page(content: bytes, number: int) -> bytes:
    """Draw a PDF page, for browsers that cannot show PDFs inside a page.

    Args:
        content: The whole PDF.
        number: The page, starting at 1.

    Returns:
        A JPEG picture.

    Raises:
        NotFoundError: If there is no such page.
    """
    with _PDFIUM, _open_pdf(content) as document:
        if not 1 <= number <= len(document):
            raise NotFoundError("That page does not exist.")
        page = document[number - 1]
        image = page.render(scale=_VIEW_WIDTH / max(page.get_width(), 1)).to_pil().convert("RGB")
    out = io.BytesIO()
    image.save(out, "JPEG", quality=85)
    return out.getvalue()


def _read_pdf(content: bytes) -> Reading:
    """Read each page's own text, or OCR it when there is hardly any."""
    limit = get_settings().resumes.max_pages
    with _PDFIUM, _open_pdf(content) as document:
        count = len(document)
    if count > limit:
        raise AppError(f"This PDF has {count} pages; the limit is {limit}.")
    pages: list[str] = []
    recognised_pages = 0
    for index in range(count):
        with _PDFIUM, _open_pdf(content) as document:
            page = document[index]
            text = page.get_textpage().get_text_bounded()
            scanned = _letters(text) < _MIN_PAGE_LETTERS
            image = (
                page.render(scale=_OCR_DPI / 72, grayscale=True).to_pil().copy()
                if scanned
                else None
            )
        # OCR is slow, so it runs while others can use PDFium.
        recognised = _ocr(image) if image else ""
        better = _letters(recognised) > _letters(text)
        recognised_pages += better
        pages.append(recognised if better else text)
    method = TextMethod.OCR if recognised_pages == len(pages) else TextMethod.MIXED
    return Reading(pages, method if recognised_pages else TextMethod.EMBEDDED)


def _letters(text: str) -> int:
    """Count letters and digits."""
    return sum(char.isalnum() for char in text)


def _read_image(content: bytes) -> str:
    """OCR a photo or scan."""
    try:
        with Image.open(io.BytesIO(content), formats=("PNG", "JPEG")) as image:
            upright = ImageOps.exif_transpose(image).convert("L")
    except (UnidentifiedImageError, OSError, Image.DecompressionBombError) as error:
        raise AppError("This picture is damaged or too large.") from error
    return _ocr(upright)


def _ocr(image: Image.Image) -> str:
    """Recognise the text in a picture with Tesseract."""
    image.thumbnail((_MAX_IMAGE_SIDE, _MAX_IMAGE_SIDE))
    with tesserocr.PyTessBaseAPI(path=_TESSDATA, lang="eng", psm=tesserocr.PSM.AUTO) as api:
        api.SetImage(image)
        return str(api.GetUTF8Text())


def _read_docx(content: bytes) -> str:
    """Read a Word file's header, body, text boxes and footer."""
    with zipfile.ZipFile(io.BytesIO(content)) as archive:
        names = archive.namelist()
        parts = [
            *sorted(name for name in names if re.fullmatch(r"word/header\d*\.xml", name)),
            "word/document.xml",
            *sorted(name for name in names if re.fullmatch(r"word/footer\d*\.xml", name)),
        ]
        if sum(archive.getinfo(name).file_size for name in parts) > _MAX_XML_BYTES:
            raise AppError("This Word file is too large to read.")
        try:
            lines = [line for name in parts for line in _paragraphs(fromstring(archive.read(name)))]
        except (ValueError, SyntaxError, zipfile.BadZipFile) as error:
            raise AppError("This Word file is damaged. Try saving it again.") from error
    # Headers repeat for first, odd and even pages.
    return "\n".join(dict.fromkeys(line for line in lines if line.strip()))


def _paragraphs(root: Element) -> Iterator[str]:
    """List the text of each paragraph in reading order."""
    boxes: list[Element] = []

    def text(node: Element) -> str:
        """Join a paragraph's text, setting text boxes aside."""
        pieces = []
        for child in node:
            if child.tag == f"{_WORD}txbxContent":
                boxes.append(child)
            elif child.tag == f"{_WORD}t":
                pieces.append(child.text or "")
            elif child.tag == f"{_WORD}tab":
                pieces.append(" ")
            elif child.tag in {f"{_WORD}br", f"{_WORD}cr"}:
                pieces.append("\n")
            elif child.tag not in {_FALLBACK, f"{_WORD}pPr", f"{_WORD}del"}:
                pieces.append(text(child))
        return "".join(pieces)

    for node in root:
        if node.tag == f"{_WORD}p":
            bullet = "- " if node.find(f"{_WORD}pPr/{_WORD}numPr") is not None else ""
            line = text(node)
            yield f"{bullet}{line}" if line.strip() else ""
            while boxes:
                yield from _paragraphs(boxes.pop(0))
        elif node.tag != _FALLBACK:
            yield from _paragraphs(node)
