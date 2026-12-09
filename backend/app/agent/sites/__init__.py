from app.agent.sites.amazon import AmazonAdapter
from app.agent.sites.base import AgentContext, SiteAdapter
from app.agent.sites.daraz import DarazAdapter
from app.agent.sites.etsy import EtsyAdapter
from app.agent.sites.shopify import ClearlidzAdapter
from app.config import Settings

ADAPTERS: dict[str, type[SiteAdapter]] = {
    "amazon": AmazonAdapter,
    "etsy": EtsyAdapter,
    "clearlidz": ClearlidzAdapter,
    "daraz": DarazAdapter,
}


def base_url_for(site: str, settings: Settings) -> str:
    return {
        "amazon": settings.amazon_base_url,
        "etsy": settings.etsy_base_url,
        "clearlidz": settings.clearlidz_base_url,
        "daraz": settings.daraz_base_url,
    }[site]


__all__ = ["ADAPTERS", "AgentContext", "SiteAdapter", "base_url_for"]
