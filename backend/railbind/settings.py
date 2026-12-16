"""Static installation settings. Tenant selection never comes from a caller."""
import os
import re


def positive_env(name, default, upper):
    value = int(os.getenv(name, str(default)))
    if not 1 <= value <= upper:
        raise ValueError(f"Invalid {name}")
    return value


def installation(mode):
    env = os.getenv("RB_ENV", "development")
    if env not in ("development", "production"):
        raise ValueError("Unrecognized RB_ENV")
    production = env == "production"
    tenant = os.getenv("RB_TENANT", "" if production else "local")
    if not re.fullmatch(r"[A-Za-z0-9_.@-]{1,96}", tenant):
        raise ValueError("Invalid tenant")
    if production and mode == "all":
        raise ValueError("Use separate admin and runtime services behind gateways")
    return tenant, production


def verify_database(dsn):
    """Reject ambiguous connection settings before connecting to a production database."""
    from psycopg.conninfo import conninfo_to_dict

    try:
        config = conninfo_to_dict(dsn)
    except Exception:
        raise ValueError("Invalid PostgreSQL settings") from None
    if (not dsn.startswith(("postgres://", "postgresql://"))
            or config.get("sslmode") != "verify-full" or not config.get("sslrootcert")
            or not config.get("host") or "/" in config["host"] or not config.get("dbname")
            or any(not host.strip() for host in config["host"].split(","))
            or config.get("target_session_attrs", "read-write") not in ("any", "read-write", "primary")
            or config.get("service")):
        raise ValueError("Use a named PostgreSQL database with sslmode=verify-full and sslrootcert")


def check_production(mode, database, hosts, origin):
    """Check immutable infrastructure configuration. Access decisions belong to gateways."""
    from urllib.parse import urlsplit
    from .wire_json import decode
    from .models import pinned_ip
    from .tls import trust_store

    verify_database(database)
    if not os.getenv("RB_HOSTS") or any(
            not re.fullmatch(r"[a-zA-Z0-9.-]+", host) for host in hosts):
        raise ValueError("Specify explicit host names")
    if mode == "admin":
        parsed = urlsplit(origin)
        if (parsed.scheme != "https" or not parsed.hostname or parsed.hostname not in hosts
                or parsed.path or parsed.username is not None or parsed.query or parsed.fragment):
            raise ValueError("Specify the admin HTTPS origin and matching RB_HOSTS")
        if os.getenv("RB_WORKER_URL"):
            from .documents import enabled
            if not enabled():
                raise ValueError("Invalid HTTPS worker endpoint")
    try:
        mapping = decode(os.getenv("RB_ENDPOINTS", "{}"))
        if not isinstance(mapping, dict) or not mapping:
            raise ValueError
        for url, config in mapping.items():
            if set(config) != {"ip", "profiles"} or not isinstance(config["ip"], str):
                raise ValueError
            profiles = config["profiles"]
            if not isinstance(profiles, list) or not profiles or not set(profiles) <= {
                    "classifier", "json-chat", "chat", "mcp", "embedding"}:
                raise ValueError
            parsed = urlsplit(url)
            if parsed.port == 0:
                raise ValueError
            pinned_ip({"url": url, "profile": profiles[0]})
        trust_store()
    except Exception:
        raise ValueError("Invalid RB_ENDPOINTS or CA bundle") from None
