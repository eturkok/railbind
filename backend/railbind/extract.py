"""Untrusted data parser. This module is invoked only by the scanner worker."""
import os
import sys


def extract(payload, kind):
    if kind == "txt":
        if b"\x00" in payload or payload.startswith(b"%PDF-"):
            raise ValueError
        return payload.decode("utf-8-sig", "strict")
    if kind != "pdf" or not payload.startswith(b"%PDF-") or not payload.rstrip().endswith(b"%%EOF"):
        raise ValueError
    import io
    import logging
    logging.disable(logging.CRITICAL)
    from pypdf import PdfReader
    doc = PdfReader(io.BytesIO(payload), strict=True)
    if doc.is_encrypted or not 1 <= len(doc.pages) <= 100:
        raise ValueError
    root = doc.trailer["/Root"]
    if any(k in root for k in ("/OpenAction", "/AA", "/Names", "/AcroForm")):
        raise ValueError
    pages = []
    for page in doc.pages:
        if page.get("/AA"):
            raise ValueError
        text = page.extract_text()
        if not text or not text.strip():
            raise ValueError
        pages.append(text)
    return "\n".join(pages)


if __name__ == "__main__":
    try:
        import resource
        resource.setrlimit(resource.RLIMIT_CPU, (6, 7))
        if sys.platform == "linux":
            resource.setrlimit(resource.RLIMIT_AS, (384 << 20, 384 << 20))
        resource.setrlimit(resource.RLIMIT_FSIZE, (0, 0))
        data = sys.stdin.buffer.read((5 << 20)+1)
        if not 0 < len(data) <= (5 << 20):
            raise ValueError
        value = extract(data, sys.argv[1])
        if not value.strip() or len(value)>240000 or any(ord(c)<32 and c not in "\n\r\t" for c in value):
            raise ValueError
        sys.stdout.buffer.write(value.encode("utf-8"))
    except Exception:
        os._exit(2)
