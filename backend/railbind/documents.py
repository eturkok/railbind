"""Ephemeral document retrieval. All document data has request scope."""
import base64
import binascii
import os
import re
from urllib.parse import urlsplit
import httpx
from .tls import trust_store

from . import models
from .contracts import Fault


def enabled():
    url = urlsplit(os.getenv("RB_WORKER_URL", ""))
    schemes = {"https"} if os.getenv("RB_ENV") == "production" else {"https", "http"}
    return bool(url.scheme in schemes and url.hostname and not url.query and not url.fragment
                and not url.username)


async def prepare(trial):
    if not enabled():
        raise Fault("WORKER_UNAVAILABLE", 503)
    try:
        raw = base64.b64decode(trial.document, validate=True)
    except (binascii.Error, ValueError):
        raise Fault("INVALID_FILE") from None
    if not 0 < len(raw) <= 5*1024*1024:
        raise Fault("INVALID_SIZE", 413)
    try:
        url = os.environ["RB_WORKER_URL"].rstrip("/") + "/extract/" + trial.file_type
        async with httpx.AsyncClient(verify=trust_store(), timeout=25, trust_env=False, follow_redirects=False) as client:
            response = await client.post(url, content=raw,
                headers={"Content-Type":"application/octet-stream"})
            if response.status_code in (413,422):
                raise Fault("INVALID_FILE", response.status_code)
            response.raise_for_status()
            text = response.content.decode("utf-8")
            if not text.strip() or len(text)>240000:
                raise Fault("INVALID_FILE")
            return text
    except (httpx.HTTPError, UnicodeError):
        raise Fault("WORKER_UNAVAILABLE", 503) from None


def chunks(text):
    # Approximate tokens by whitespace. Reject pathological inputs instead of silently truncating.
    words = list(re.finditer(r"\S+", text))
    result = []
    for i in range(0, len(words), 340):
        last = min(i+400, len(words))
        piece = text[words[i].start():words[last-1].end()]
        if len(piece) > 16000 or len(result) >= 128:
            raise Fault("DOCUMENT_LIMIT", 422)
        result.append(piece)
        if last == len(words):
            break
    if not result:
        raise Fault("INVALID_FILE")
    return result


async def retrieve(profile, question, pieces):
    vectors = []
    batch = [question, *pieces]
    if profile["role"] != "Embedding" or profile["profile"] != "embedding":
        raise Fault("INVALID_EMBEDDING", 422)
    for i in range(0, len(batch), 12):
        vectors.extend(await models.embed(profile, batch[i:i+12]))
    if len({len(v) for v in vectors}) != 1:
        raise Fault("INVALID_VECTOR", 503)
    q = vectors[0]

    def score(v):
        return sum(a * b for a, b in zip(q, v))

    ranked = sorted(((score(v), i) for i,v in enumerate(vectors[1:])), reverse=True)
    return [(i+1, pieces[i]) for confidence,i in ranked[:3] if confidence >= profile["threshold"]]
