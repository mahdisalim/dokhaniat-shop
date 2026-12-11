"""Neutral service name configured by the deployment."""
import os

BRAND_NAME: str = (os.environ.get("BRAND_NAME") or "Marketplace").strip() or "Marketplace"
