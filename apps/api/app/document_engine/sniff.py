"""Content-based type checks (spec §4.2): the extension is never trusted."""
import io
import zipfile

from app.core.config import settings

OLE = b"\xd0\xcf\x11\xe0\xa1\xb1\x1a\xe1"  # encrypted Office files are OLE containers


class Rejected(Exception):
    def __init__(self, code: str):
        self.code = code


def sniff(data: bytes) -> str:
    """Returns 'pdf' or 'docx', or raises Rejected."""
    # shortcut: magic bytes + ZIP structure instead of libmagic (no native DLL on Windows); same verdicts for PDF/DOCX
    if data[:1024].lstrip().startswith(b"%PDF-"):
        return "pdf"
    if data.startswith(OLE):
        raise Rejected("PASSWORD_PROTECTED")
    if data.startswith(b"PK\x03\x04"):
        check_zip(data)
        return "docx"
    raise Rejected("UNSUPPORTED_TYPE")


def check_zip(data: bytes) -> None:
    """ZIP-bomb guard: entry count, total uncompressed size, per-entry ratio."""
    try:
        z = zipfile.ZipFile(io.BytesIO(data))
        infos = z.infolist()
    except zipfile.BadZipFile:
        raise Rejected("CORRUPTED")
    if len(infos) > settings.zip_max_entries:
        raise Rejected("ARCHIVE_TOO_LARGE")
    total = sum(i.file_size for i in infos)
    if total > settings.zip_max_uncompressed_mb * 1024 * 1024:
        raise Rejected("ARCHIVE_TOO_LARGE")
    for i in infos:
        if i.compress_size and i.file_size / i.compress_size > settings.zip_max_ratio:
            raise Rejected("ARCHIVE_TOO_LARGE")
    if "word/document.xml" not in {i.filename for i in infos}:
        raise Rejected("UNSUPPORTED_TYPE")
