"""Live tiered web evidence retrieval (RAG) returning strictly real, verifiable URLs."""

from __future__ import annotations

import re
from urllib.parse import urlparse
import requests
import wikipedia

from app.config import GOOGLE_FACT_CHECK_API_KEY, TAVILY_API_KEY
from app.database import get_domain_policy
from app.models import SourceItem


def classify_domain_credibility(url: str) -> tuple[str, str, int, bool]:
    """Return (domain, credibility_tag, tier, is_blocked) using DB policy + domain heuristics."""
    domain = (urlparse(url).hostname or "").lower().replace("www.", "")
    if not domain:
        return "web", "Web Source", 3, False

    policy = get_domain_policy(domain)
    if policy:
        if policy.get("status") == "blocked":
            return domain, "Blocked Source", 3, True
        return domain, policy.get("source_type") or "Trusted Source", int(policy.get("tier") or 2), False

    if any(
        d in domain
        for d in ("who.int", "cdc.gov", "nih.gov", "nasa.gov", "nist.gov", "rbi.org.in", "pib.gov.in", "npci.org.in", "sec.gov", "energy.gov")
    ) or domain.endswith((".gov", ".gov.in", ".mil")):
        return domain, "Official / Gov", 1, False

    if any(d in domain for d in ("pubmed", "nature.com", "sciencedirect", "ieee.org", "nejm.org", "thelancet.com", "arxiv.org")) or domain.endswith(
        (".edu", ".ac.in")
    ):
        return domain, "Research / Academic", 1, False

    if any(
        d in domain
        for d in (
            "reuters.com",
            "apnews.com",
            "bbc.com",
            "thehindu.com",
            "indianexpress.com",
            "snopes.com",
            "altnews.in",
            "politifact.com",
            "factcheck.org",
            "boomlive.in",
        )
    ):
        return domain, "Trusted News / Fact-Check", 2, False

    if "wikipedia.org" in domain:
        return domain, "Encyclopedia", 3, False

    return domain, "Web Source", 3, False


def _search_google_fact_check(query: str, max_results: int = 3) -> list[SourceItem]:
    """Query Google Fact Check Tools API (v1alpha1/claims:search) when API key is configured."""
    if not GOOGLE_FACT_CHECK_API_KEY:
        return []
    try:
        resp = requests.get(
            "https://factchecktools.googleapis.com/v1alpha1/claims:search",
            params={"query": query, "key": GOOGLE_FACT_CHECK_API_KEY, "pageSize": max_results},
            timeout=8,
        )
        if resp.status_code != 200:
            return []
        claims = resp.json().get("claims") or []
        items: list[SourceItem] = []
        for entry in claims:
            claim_text = (entry.get("text") or "").strip()
            for review in entry.get("claimReview") or []:
                url = (review.get("url") or "").strip()
                if not url.startswith(("http://", "https://")):
                    continue
                domain, tag, tier, is_blocked = classify_domain_credibility(url)
                if is_blocked:
                    continue
                pub_name = ((review.get("publisher") or {}).get("name") or domain).strip()
                rating = (review.get("textualRating") or "").strip()
                title = (review.get("title") or f"{pub_name}: {rating or claim_text}")[:140]
                snippet = f"Rating: {rating}. Claim: {claim_text}" if rating else claim_text
                pub_date = (review.get("reviewDate") or entry.get("claimDate") or "")[:10] or None
                items.append(
                    SourceItem(
                        title=title,
                        url=url,
                        domain=domain,
                        snippet=snippet[:260],
                        credibility_tag="Trusted News / Fact-Check" if tier > 2 else tag,
                        tier=min(tier, 2),
                        published_date=pub_date,
                    )
                )
        return items[:max_results]
    except Exception:
        return []


def _search_tavily(query: str, max_results: int = 4) -> list[SourceItem]:
    """Query Tavily Search API when TAVILY_API_KEY is configured."""
    if not TAVILY_API_KEY:
        return []
    try:
        resp = requests.post(
            "https://api.tavily.com/search",
            json={
                "api_key": TAVILY_API_KEY,
                "query": query,
                "search_depth": "basic",
                "max_results": max_results,
            },
            timeout=10,
        )
        if resp.status_code != 200:
            return []
        data = resp.json()
        items: list[SourceItem] = []
        for res in data.get("results", []):
            url = (res.get("url") or "").strip()
            if not url.startswith(("http://", "https://")):
                continue
            domain, tag, tier, is_blocked = classify_domain_credibility(url)
            if is_blocked:
                continue
            items.append(
                SourceItem(
                    title=(res.get("title") or domain)[:140],
                    url=url,
                    domain=domain,
                    snippet=(res.get("content") or "")[:260],
                    credibility_tag=tag,
                    tier=tier,
                    published_date=(res.get("published_date") or "")[:10] or None,
                )
            )
        return items
    except Exception:
        return []


def _search_wikipedia(query: str, max_results: int = 2) -> list[SourceItem]:
    """Query Wikipedia search + summary API as a clean zero-key factual baseline."""
    items: list[SourceItem] = []
    try:
        titles = wikipedia.search(query, results=max_results)
        for title in titles:
            try:
                page = wikipedia.page(title, auto_suggest=False)
                domain, tag, tier, is_blocked = classify_domain_credibility(page.url)
                if is_blocked:
                    continue
                items.append(
                    SourceItem(
                        title=page.title[:140],
                        url=page.url,
                        domain=domain,
                        snippet=(page.summary or "")[:260].replace("\n", " "),
                        credibility_tag=tag,
                        tier=tier,
                    )
                )
            except Exception:
                continue
    except Exception:
        return []
    return items


def _search_duckduckgo_instant(query: str, max_results: int = 3) -> list[SourceItem]:
    """Query DuckDuckGo Instant Answer JSON API for additional verified links."""
    try:
        resp = requests.get(
            "https://api.duckduckgo.com/",
            params={"q": query, "format": "json", "no_html": "1", "skip_disambig": "1"},
            timeout=6,
        )
        if resp.status_code != 200:
            return []
        data = resp.json()
        items: list[SourceItem] = []
        abstract_url = (data.get("AbstractURL") or "").strip()
        if abstract_url.startswith(("http://", "https://")):
            domain, tag, tier, is_blocked = classify_domain_credibility(abstract_url)
            if not is_blocked:
                items.append(
                    SourceItem(
                        title=(data.get("Heading") or domain)[:140],
                        url=abstract_url,
                        domain=domain,
                        snippet=(data.get("AbstractText") or "")[:260],
                        credibility_tag=tag,
                        tier=tier,
                    )
                )
        for topic in data.get("RelatedTopics", [])[:max_results]:
            if isinstance(topic, dict) and topic.get("FirstURL"):
                url = topic["FirstURL"]
                domain, tag, tier, is_blocked = classify_domain_credibility(url)
                if is_blocked:
                    continue
                items.append(
                    SourceItem(
                        title=(topic.get("Text") or domain)[:100],
                        url=url,
                        domain=domain,
                        snippet=(topic.get("Text") or "")[:240],
                        credibility_tag=tag,
                        tier=tier,
                    )
                )
        return items[:max_results]
    except Exception:
        return []


def _relevance_score(item: SourceItem, query_tokens: set[str]) -> int:
    text = f"{item.title} {item.snippet}".lower()
    return sum(1 for tok in query_tokens if tok in text)


def search_evidence(query: str, max_results: int = 4) -> list[SourceItem]:
    """Gather, deduplicate, and rank real external sources using Tier 1 > Tier 2 > Tier 3."""
    results: list[SourceItem] = []

    if GOOGLE_FACT_CHECK_API_KEY:
        results.extend(_search_google_fact_check(query, max_results=3))
    if TAVILY_API_KEY:
        results.extend(_search_tavily(query, max_results=max_results))
    if len(results) < max_results:
        results.extend(_search_duckduckgo_instant(query, max_results=2))
    if len(results) < max_results:
        results.extend(_search_wikipedia(query, max_results=2))

    seen_urls: set[str] = set()
    deduped: list[SourceItem] = []
    for item in results:
        if item.url not in seen_urls:
            seen_urls.add(item.url)
            deduped.append(item)

    query_tokens = {tok for tok in re.findall(r"[a-z0-9]{3,}", query.lower())}
    ranked = sorted(
        deduped,
        key=lambda src: (src.tier, -_relevance_score(src, query_tokens)),
    )
    return ranked[:max_results]
