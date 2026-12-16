"""TLS verification for model, MCP and document services."""
from functools import lru_cache
import os
import ssl


@lru_cache(maxsize=1)
def trust_store():
    ctx = ssl.create_default_context()
    if path := os.getenv("RB_CA_FILE"):
        ctx.load_verify_locations(cafile=path)
    ctx.minimum_version = ssl.TLSVersion.TLSv1_2
    return ctx
