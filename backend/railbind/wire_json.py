"""Shared JSON decoding for requests, upstream replies and policy verdicts."""
import json


def unique_object(pairs):
    result = dict(pairs)
    if len(result) != len(pairs):
        raise ValueError("duplicate JSON key")
    return result


def decode(raw):
    if isinstance(raw, (bytes, bytearray)):
        raw = raw.decode("utf-8")
    value = json.loads(raw, object_pairs_hook=unique_object)
    # Reject non-finite numbers and invalid Unicode before evaluation or a network call.
    json.dumps(value, allow_nan=False, ensure_ascii=False).encode()
    return value
