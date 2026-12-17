"""Request-aware wrapper around the pure client-address rule in clientip.py."""

from fastapi import Request

from app.core.clientip import pick_client_ip
from app.core.config import get_settings


def client_ip(request: Request) -> str:
    return pick_client_ip(request.headers.get("x-forwarded-for"), request.client.host if request.client else None, get_settings().trusted_proxy_hops)
