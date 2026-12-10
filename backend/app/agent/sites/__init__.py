from app.agent.sites.base import AgentContext, SiteAdapter
from app.agent.sites.daraz import DarazAdapter
from app.config import Settings

ADAPTERS: dict[str, type[SiteAdapter]] = {"daraz": DarazAdapter}
DEFAULT_SITE = "daraz"


def base_url_for(site: str, settings: Settings) -> str:
    return {"daraz": settings.daraz_base_url}[site]


__all__ = ["ADAPTERS", "DEFAULT_SITE", "AgentContext", "SiteAdapter", "base_url_for"]
