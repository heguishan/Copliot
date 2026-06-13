import ipaddress
import socket
from typing import Iterable, List, Optional
from urllib.parse import urlparse


class ToolCallSecurityError(ValueError):
    pass


def parse_allowed_domains(value) -> List[str]:
    if not value:
        return []
    if isinstance(value, str):
        items = value.split(",")
    else:
        items = list(value)
    domains = []
    for item in items:
        domain = str(item or "").strip().lower()
        if not domain:
            continue
        if "://" in domain:
            domain = urlparse(domain).hostname or ""
        domain = domain.lstrip(".")
        if domain and domain not in domains:
            domains.append(domain)
    return domains


def validate_tool_url(url: str, allowed_domains: Optional[Iterable[str]] = None, resolve_dns: bool = False) -> str:
    parsed = urlparse(str(url or "").strip())
    if parsed.scheme not in {"http", "https"}:
        raise ToolCallSecurityError("Tool URL must use http or https.")
    if not parsed.hostname:
        raise ToolCallSecurityError("Tool URL must include a hostname.")

    host = parsed.hostname.strip().lower().rstrip(".")
    if _is_blocked_hostname(host):
        raise ToolCallSecurityError("Tool URL host is blocked.")

    domains = parse_allowed_domains(allowed_domains)
    if domains and not _host_matches_allowed_domain(host, domains):
        raise ToolCallSecurityError("Tool URL host is not in allowed domains.")

    if _is_private_ip(host):
        raise ToolCallSecurityError("Tool URL resolves to a blocked private address.")

    if resolve_dns:
        for address in _resolve_host_addresses(host):
            if _is_private_ip(address):
                raise ToolCallSecurityError("Tool URL resolves to a blocked private address.")

    return url


def response_body_size(response) -> int:
    content = getattr(response, "content", b"") or b""
    if isinstance(content, str):
        return len(content.encode("utf-8"))
    return len(content)


def _host_matches_allowed_domain(host: str, domains: Iterable[str]) -> bool:
    return any(host == domain or host.endswith(f".{domain}") for domain in domains)


def _is_blocked_hostname(host: str) -> bool:
    return host in {"localhost"} or host.endswith(".localhost")


def _is_private_ip(value: str) -> bool:
    try:
        address = ipaddress.ip_address(value)
    except ValueError:
        return False
    return (
        address.is_private
        or address.is_loopback
        or address.is_link_local
        or address.is_multicast
        or address.is_reserved
        or address.is_unspecified
    )


def _resolve_host_addresses(host: str) -> List[str]:
    try:
        return list({
            item[4][0]
            for item in socket.getaddrinfo(host, None)
            if item and item[4]
        })
    except socket.gaierror as exc:
        raise ToolCallSecurityError("Tool URL host could not be resolved.") from exc
