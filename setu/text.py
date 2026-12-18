"""Read-only access to the inputs: Distill's extracted text, Crawl's blobs, Distill's Library (citation map).

Setu never writes to any of these. Its own output (database, pdftotext copies, pages) goes under ~/tbdata/setu/.
"""
from pathlib import Path
import gzip
import sqlite3
import subprocess

HOME = Path.home()
DISTILL_TEXT = HOME / 'tbdata' / 'distill' / 'text'
BLOBS = HOME / 'tbdata' / 'blobs'
LIBRARY_DB = HOME / 'tbdata' / 'distill' / 'library.db'
DATA = HOME / 'tbdata' / 'setu'
OWN_TEXT = DATA / 'text'

# The inputs, by content hash (sha256 of the original file, as Crawl stores it).
SOURCES = {
    'a61': '73d264fd05bc3b19ee003f399aeb50faf7ea36a42f345fa94ebb9b3a2ad0cb93',  # Income-tax Act, 1961, as amended by Finance Act, 2026 (incometaxindia.gov.in print)
    'a25': 'ee2a32197b8935636c97efbbbf6fc198b3d30a5694bc9ce2c28c6764fa65ab7f',  # Income-tax Act, 2025 (30 of 2025), as amended by Finance Act, 2026
    'nav': '55f4515a9ea95087af5cd9a6923d3a95ac57a2399c7b2bd87c240195b7c37c2c',  # CBDT navigator: 1961 sections -> February 2025 draft Bill
    'faq': 'cf1d4ad8e7c7bc144dae8102f0418b2b8bbf4e2789e9a10dabf296fe8c43b62a',  # CBDT FAQs on interplay and transition, 1961 -> 2025
}


def distill_text(sha: str) -> str:
    """The text Distill extracted for a document (the offsets Setu stores refer to this exact string)."""
    p = DISTILL_TEXT / sha[:2] / f'{sha}.txt.gz'
    with gzip.open(p, 'rt', encoding='utf-8', errors='replace') as f:
        return f.read()


def blob_path(sha: str) -> Path:
    return BLOBS / sha[:2] / sha[2:4] / sha


def layout_text(sha: str) -> str:
    """pdftotext -layout of the original PDF, cached in Setu's own text folder (tables keep their columns)."""
    out = OWN_TEXT / f'{sha}.layout.txt'
    if not out.exists():
        OWN_TEXT.mkdir(parents=True, exist_ok=True)
        subprocess.run(['pdftotext', '-layout', str(blob_path(sha)), str(out)], check=True, timeout=600)
    return out.read_text(encoding='utf-8', errors='replace')


def library() -> sqlite3.Connection:
    c = sqlite3.connect(f'file:{LIBRARY_DB}?mode=ro', uri=True, timeout=30)
    c.row_factory = sqlite3.Row
    return c


def doc_meta(shas) -> dict:
    """Title, URL, court and date of documents in the Library, keyed by sha."""
    shas = list(shas)
    out = {}
    with library() as c:
        for i in range(0, len(shas), 500):
            part = shas[i:i + 500]
            q = f"SELECT sha, title, url, court, date, doc_type, chars FROM lib_docs WHERE sha IN ({','.join('?' * len(part))})"
            for r in c.execute(q, part):
                out[r['sha']] = dict(r)
    return out
