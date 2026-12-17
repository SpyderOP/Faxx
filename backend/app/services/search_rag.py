"""Source domain classification, blocklist enforcement, and live URL reachability validation.

No external RAG scraping (no Wikipedia, no DuckDuckGo, no RSS). Verification relies directly
on the AI chatbot API(s), and this module validates/classifies the URLs the AI cites.
"""

from __future__ import annotations

import concurrent.futures
from urllib.parse import urlparse

import requests

from app.database import get_domain_policy
from app.models import SourceItem

DISALLOWED_DOMAINS = (
    "wikipedia.org",
    "wikimedia.org",
    "wiktionary.org",
    "duckduckgo.com",
)

TIER_1_DOMAINS = (
    "who.int",
    "cdc.gov",
    "nih.gov",
    "nasa.gov",
    "nist.gov",
    "faa.gov",
    "fda.gov",
    "rbi.org.in",
    "pib.gov.in",
    "npci.org.in",
    "sec.gov",
    "energy.gov",
    "noaa.gov",
    "esa.int",
    "isro.gov.in",
    "defense.gov",
    "pentagon.mil",
    "airandspace.si.edu",
    "si.edu",
    "icmr.gov.in",
    "mohfw.gov.in",
    "unesco.org",
    "un.org",
    "worldbank.org",
    "imf.org",
    "abs.gov.au",
    "ons.gov.uk",
    "statcan.gc.ca",
    "census.gov",
    "fai.org",
    "gmc.bt",
    "nsb.gov.bt",
    "europa.eu",
    "pubmed",
    "nature.com",
    "sciencedirect",
    "ieee.org",
    "nejm.org",
    "thelancet.com",
    "arxiv.org",
    "science.org",
    "intel.com",
    "amd.com",
    "apple.com",
    "support.apple.com",
    "microsoft.com",
    "ecfr.gov",
    "federalregister.gov",
    "congress.gov",
    "supremecourt.gov",
    "sci.gov.in",
)

TIER_2_DOMAINS = (
    "reuters.com",
    "apnews.com",
    "bbc.com",
    "bbc.co.uk",
    "thehindu.com",
    "indianexpress.com",
    "snopes.com",
    "altnews.in",
    "politifact.com",
    "factcheck.org",
    "boomlive.in",
    "afp.com",
    "dw.com",
    "npr.org",
    "pbs.org",
    "economist.com",
    "ft.com",
    "nytimes.com",
    "washingtonpost.com",
    "theguardian.com",
    "scientificamerican.com",
    "nationalgeographic.com",
    "britannica.com",
    "mayoclinic.org",
    "clevelandclinic.org",
    "webmd.com",
    "healthline.com",
    "arstechnica.com",
    "tomshardware.com",
    "anandtech.com",
    "smithsonianmag.com",
    "space.com",
    "ndtv.com",
    "livemint.com",
    "business-standard.com",
    "economictimes.indiatimes.com",
    "hindustantimes.com",
)

_BROWSER_UA = (
    "Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
    "AppleWebKit/537.36 (KHTML, like Gecko) Chrome/126.0.0.0 Safari/537.36"
)


def is_disallowed_domain(domain: str) -> bool:
    """Return True if domain belongs to Wikipedia or DuckDuckGo ecosystems."""
    lowered = (domain or "").lower().strip()
    return any(blocked in lowered for blocked in DISALLOWED_DOMAINS)


def classify_domain_credibility(url: str) -> tuple[str, str, int, bool]:
    """Return (domain, credibility_tag, tier, is_blocked) using DB policy + domain heuristics."""
    parsed = urlparse((url or "").strip())
    domain = (parsed.hostname or "").lower().replace("www.", "")
    if not domain:
        return "web", "Web Source", 3, False

    if is_disallowed_domain(domain):
        return domain, "Blocked Source", 3, True

    policy = get_domain_policy(domain)
    if policy:
        if policy.get("status") == "blocked":
            return domain, "Blocked Source", 3, True
        return domain, policy.get("source_type") or "Trusted Source", int(policy.get("tier") or 2), False

    if any(d in domain for d in TIER_1_DOMAINS) or domain.endswith(
        (".gov", ".gov.in", ".gov.au", ".gov.uk", ".gov.sg", ".gov.nz", ".gc.ca", ".mil", ".edu", ".edu.au", ".ac.in", ".ac.uk", ".int")
    ):
        tag = "Research / Academic" if (
            any(d in domain for d in ("pubmed", "nature.com", "sciencedirect", "ieee.org", "nejm.org", "thelancet.com", "arxiv.org", "science.org"))
            or domain.endswith((".edu", ".edu.au", ".ac.in", ".ac.uk"))
        ) else "Official / Institutional"
        return domain, tag, 1, False

    if any(d in domain for d in TIER_2_DOMAINS):
        return domain, "Trusted News / Fact-Check", 2, False

    return domain, "Web Source", 3, False


def _check_single_url_live(item: SourceItem) -> tuple[SourceItem, bool, str]:
    """Verify an AI-cited URL is actually reachable (filters out hallucinated 404/dead links)."""
    if is_disallowed_domain(item.domain):
        return item, False, "disallowed_domain"

    headers = {"User-Agent": _BROWSER_UA, "Accept": "text/html,application/xhtml+xml,*/*;q=0.8"}
    try:
        resp = requests.head(item.url, headers=headers, allow_redirects=True, timeout=4)
        code = resp.status_code
        if code in {405, 403, 400, 406, 503}:
            resp = requests.get(item.url, headers=headers, allow_redirects=True, timeout=5, stream=True)
            code = resp.status_code
            resp.close()

        if 200 <= code < 400:
            # Verify redirect did not land on a disallowed domain
            final_host = (urlparse(resp.url).hostname or "").lower()
            if is_disallowed_domain(final_host):
                return item, False, "redirected_disallowed"
            return item, True, f"http_{code}"

        # Known reputable Tier 1/2 sites frequently block automated HEAD/GET with 403/401/429
        if code in {401, 403, 429} and item.tier <= 2:
            return item, True, f"bot_gated_{code}"

        # 404 / 410 / 5xx on unknown domains = dead/hallucinated URL
        return item, False, f"http_{code}"
    except requests.exceptions.ConnectionError:
        return item, False, "connection_error"
    except requests.exceptions.Timeout:
        # Don't harshly drop slow official Tier 1 portals on timeout, mark cautiously
        if item.tier == 1:
            return item, True, "timeout_tier1"
        return item, False, "timeout"
    except Exception:
        return item, False, "error"


def validate_source_urls(sources: list[SourceItem]) -> tuple[list[SourceItem], list[str]]:
    """Concurrently verify AI-cited URLs and return (live_sources, dropped_urls)."""
    if not sources:
        return [], []

    live: list[SourceItem] = []
    dropped: list[str] = []
    with concurrent.futures.ThreadPoolExecutor(max_workers=min(6, len(sources))) as pool:
        results = list(pool.map(_check_single_url_live, sources))

    for item, is_live, _reason in results:
        if is_live:
            live.append(item)
        else:
            dropped.append(item.url)
    return live, dropped


def search_evidence(_query: str, _max_results: int = 4) -> list[SourceItem]:
    """RAG search is intentionally disabled; sources must come from verified AI outputs."""
    return []
