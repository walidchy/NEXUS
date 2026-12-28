"""The services a language model can be had from with nothing but a key, and whose key is whose."""

from ipaddress import ip_address
from typing import NamedTuple
from urllib.parse import urlsplit


class Service(NamedTuple):
    """A service that needs nothing but a key: its name, where it is, and what its key is called in the store."""

    called: str
    url: str
    key: str


SERVICES = {
    "claude": Service("Claude", "https://api.anthropic.com/v1", "claude_key"),
    "openai": Service("OpenAI", "https://api.openai.com/v1", "openai_key"),
    "gemini": Service("Gemini", "https://generativelanguage.googleapis.com/v1beta/openai", "gemini_key"),
}


def service_at(url: str) -> str:
    """Which service an address belongs to. An address of nobody NEXUS knows is another service."""
    host = urlsplit(url).hostname or ""
    return next((name for name, service in SERVICES.items() if urlsplit(service.url).hostname == host), "service")


def key_name(provider: str, url: str) -> str:
    """The name of a key in the store. Each service has its own, and the key of one is never sent to another: that of
    an address somebody typed belongs to that address."""
    known, where = SERVICES.get(provider), urlsplit(url)
    return known.key if known else f"service_key@{where.netloc.rpartition('@')[2] or url}"


def whose(key: str) -> str:
    """The service a key was made by, when its beginning says so."""
    if key.startswith("sk-ant-"):
        return "claude"
    if key.startswith("AIza"):
        return "gemini"
    return "openai" if key.startswith(("sk-proj-", "sk-svcacct-")) or "T3BlbkFJ" in key else ""


def address_of(typed: str) -> str:
    """The address of a service the way NEXUS uses it, from what somebody typed or copied out of a manual."""
    url = typed.strip()
    if not url:
        raise ValueError("The address of the service is missing.")
    if "://" not in url:
        url = f"https://{url}"
    where = urlsplit(url)
    if where.scheme not in {"http", "https"} or not where.hostname:
        raise ValueError("This is not the address of a service. It looks like https://api.example.com/v1.")
    if where.scheme == "http" and not _is_near(where.hostname):
        raise ValueError("This address begins with http, so your key could be read on the way. Use https.")
    return url.rstrip("/").removesuffix("/chat/completions")


def _is_near(host: str) -> bool:
    """This computer, or one in the same house."""
    if host == "localhost" or host.endswith(".local"):
        return True
    try:
        return ip_address(host).is_private
    except ValueError:
        return "." not in host
