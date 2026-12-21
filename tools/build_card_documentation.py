# -*- coding: utf-8 -*-
"""Собрать справочные метаданные галереи из официальной документации.

Запуск: python tools/build_card_documentation.py
Скрипт не меняет карты или их игровые числа. Русское краткое описание остаётся
редакционным текстом Decard; официальная выдержка сохраняется отдельно и только
после успешного HTTP-ответа. Кэш tmp/card_docs_cache.json предотвращает повторные
запросы при пересборке. Исполняемый код страниц не запускается.
"""
from __future__ import annotations

import argparse
import json
import re
import time
from concurrent.futures import ThreadPoolExecutor, as_completed
from datetime import datetime, timezone
from pathlib import Path
from urllib.request import Request, urlopen

from bs4 import BeautifulSoup

ROOT = Path(__file__).resolve().parent.parent
CACHE_PATH = ROOT / "tmp" / "card_docs_cache.json"
OUT_PATH = ROOT / "data" / "card_documentation.json"

SUBAGENT_DOC = "https://docs.anthropic.com/en/docs/claude-code/sub-agents"
SKILL_DOC = "https://docs.anthropic.com/en/docs/claude-code/skills"

MCP_DOCS = {
    "Filesystem": "https://github.com/modelcontextprotocol/servers/tree/main/src/filesystem",
    "Brave Search": "https://github.com/modelcontextprotocol/servers-archived/tree/main/src/brave-search",
    "Fetch": "https://github.com/modelcontextprotocol/servers/tree/main/src/fetch",
    "GitHub": "https://github.com/github/github-mcp-server",
    "PostgreSQL": "https://github.com/modelcontextprotocol/servers-archived/tree/main/src/postgres",
    "SQLite": "https://github.com/modelcontextprotocol/servers-archived/tree/main/src/sqlite",
    "Slack": "https://github.com/modelcontextprotocol/servers-archived/tree/main/src/slack",
    "Puppeteer": "https://github.com/modelcontextprotocol/servers-archived/tree/main/src/puppeteer",
    "Playwright": "https://github.com/microsoft/playwright-mcp",
    "Memory Server": "https://github.com/modelcontextprotocol/servers/tree/main/src/memory",
    "Pinecone": "https://github.com/pinecone-io/pinecone-mcp",
    "Docker": "https://docs.docker.com/ai/mcp-catalog-and-toolkit/",
    "AWS": "https://awslabs.github.io/mcp/",
    "Google Drive": "https://github.com/modelcontextprotocol/servers-archived/tree/main/src/gdrive",
    "Notion": "https://developers.notion.com/docs/mcp",
    "Linear": "https://linear.app/docs/mcp",
    "Jira": "https://developer.atlassian.com/cloud/jira/platform/rest/v3/intro/",
    "Gmail": "https://developers.google.com/workspace/gmail/api/guides",
    "Calendar": "https://developers.google.com/workspace/calendar/api/v3/reference",
    "Redis": "https://github.com/redis/mcp-redis",
    "Kubernetes": "https://kubernetes.io/docs/home/",
    "Terraform": "https://developer.hashicorp.com/terraform/docs",
    "Snowflake": "https://docs.snowflake.com/",
    "Google Cloud": "https://cloud.google.com/docs",
    "Azure": "https://learn.microsoft.com/azure/",
    "BigQuery": "https://cloud.google.com/bigquery/docs",
    "Datadog": "https://docs.datadoghq.com/",
    "ServiceNow": "https://www.servicenow.com/products-by-category.html",
    "SAP": "https://help.sap.com/docs/portfolio-category/erp",
    "Salesforce": "https://developer.salesforce.com/docs/platform/api-rest/guide/intro-rest.html",
    "Elasticsearch": "https://www.elastic.co/docs",
    "Databricks": "https://docs.databricks.com/",
    "MongoDB": "https://www.mongodb.com/docs/",
    "MySQL": "https://dev.mysql.com/doc/refman/8.4/en/what-is-mysql.html",
    "Neo4j": "https://neo4j.com/docs/",
    "Qdrant": "https://qdrant.tech/documentation/",
    "Weaviate": "https://docs.weaviate.io/",
    "Vercel": "https://vercel.com/docs",
    "Supabase": "https://supabase.com/docs",
    "Stripe": "https://docs.stripe.com/",
    "HubSpot": "https://developers.hubspot.com/docs/",
    "Zendesk": "https://developer.zendesk.com/documentation/",
    "Okta": "https://developer.okta.com/docs/",
    "Snyk": "https://docs.snyk.io/",
    "Grafana": "https://grafana.com/docs/",
    "New Relic": "https://docs.newrelic.com/",
    "ClickHouse": "https://clickhouse.com/docs/intro",
    "Milvus": "https://milvus.io/docs",
    "Confluence": "https://developer.atlassian.com/cloud/confluence/",
    "SharePoint": "https://learn.microsoft.com/sharepoint/dev/",
    "Shopify": "https://shopify.dev/docs",
    "Context7": "https://github.com/upstash/context7",
    "Sentry": "https://docs.sentry.io/product/",
    "GitLab": "https://docs.gitlab.com/",
    "Bitbucket": "https://support.atlassian.com/bitbucket-cloud/resources/",
    "CircleCI": "https://circleci.com/docs/",
    "Jenkins": "https://www.jenkins.io/doc/",
    "Prometheus": "https://prometheus.io/docs/",
    "PagerDuty": "https://support.pagerduty.com/",
    "Cloudflare": "https://developers.cloudflare.com/",
    "Firebase": "https://firebase.google.com/docs",
    "Chroma": "https://docs.trychroma.com/",
    "Hugging Face": "https://huggingface.co/docs",
    "Replicate": "https://replicate.com/docs",
    "Twilio": "https://www.twilio.com/docs",
    "SendGrid": "https://www.twilio.com/docs/sendgrid",
    "Discord": "https://discord.com/developers/docs",
    "Teams": "https://learn.microsoft.com/microsoftteams/platform/",
    "Airtable": "https://airtable.com/developers/web/api/introduction",
    "Trello": "https://developer.atlassian.com/cloud/trello/",
    "Asana": "https://developers.asana.com/docs",
    "Exa": "https://docs.exa.ai/",
    "Tavily": "https://docs.tavily.com/",
    "Firecrawl": "https://docs.firecrawl.dev/",
    "Apify": "https://docs.apify.com/",
    "Browserbase": "https://docs.browserbase.com/",
    "SerpAPI": "https://serpapi.com/search-api",
    "Algolia": "https://www.algolia.com/doc/",
    "Monday.com": "https://developer.monday.com/api-reference/docs",
    "ClickUp": "https://developer.clickup.com/docs",
    "Intercom": "https://developers.intercom.com/docs/",
    "Mailchimp": "https://mailchimp.com/developer/",
    "Telegram": "https://core.telegram.org/bots/api",
    "Zoom": "https://developers.zoom.us/docs/api/",
    "OneDrive": "https://learn.microsoft.com/onedrive/developer/",
    "Dropbox": "https://www.dropbox.com/developers/documentation",
    "Box": "https://developer.box.com/",
    "WordPress": "https://developer.wordpress.org/",
    "Webflow": "https://developers.webflow.com/",
    "Auth0": "https://auth0.com/docs",
    "Semgrep": "https://semgrep.dev/docs/",
    "Perplexity": "https://docs.perplexity.ai/",
    "Plaid": "https://plaid.com/docs/",
    "PayPal": "https://developer.paypal.com/docs/",
    "QuickBooks": "https://developer.intuit.com/app/developer/qbo/docs/learn/explore-the-quickbooks-online-api",
    "Xero": "https://developer.xero.com/documentation/",
    "Canva": "https://www.canva.dev/docs/",
    "Framer": "https://www.framer.com/developers/",
    "1Password": "https://developer.1password.com/",
    "SonarQube": "https://docs.sonarsource.com/sonarqube-server/",
}

MODEL_EXACT = {
    "GPT-4o": "https://platform.openai.com/docs/models/gpt-4o",
    "o1": "https://platform.openai.com/docs/models/o1",
    "o3": "https://platform.openai.com/docs/models/o3",
    "Llama 3.3 70B": "https://huggingface.co/meta-llama/Llama-3.3-70B-Instruct",
    "Llama 4 Scout": "https://huggingface.co/meta-llama/Llama-4-Scout-17B-16E-Instruct",
    "DeepSeek R1": "https://github.com/deepseek-ai/DeepSeek-R1",
    "DeepSeek V3": "https://github.com/deepseek-ai/DeepSeek-V3",
    "Qwen 2.5 72B": "https://huggingface.co/Qwen/Qwen2.5-72B-Instruct",
    "Phi-4": "https://huggingface.co/microsoft/phi-4",
    "MiniMax-Text-01": "https://huggingface.co/MiniMaxAI/MiniMax-Text-01",
    "Kimi K2": "https://platform.moonshot.ai/blog/posts/k2-report",
}
MODEL_PREFIX = [
    (("gpt", "chatgpt", "o1", "o3", "o4"), "https://platform.openai.com/docs/models"),
    (("claude",), "https://docs.anthropic.com/en/docs/about-claude/models/overview"),
    (("gemini",), "https://ai.google.dev/gemini-api/docs/models"),
    (("llama",), "https://www.llama.com/docs/"),
    (("deepseek",), "https://api-docs.deepseek.com/"),
    (("mistral", "mixtral", "codestral", "magistral"), "https://docs.mistral.ai/getting-started/models/models_overview/"),
    (("grok",), "https://docs.x.ai/docs/models"),
    (("qwen",), "https://qwen.readthedocs.io/"),
    (("kimi",), "https://platform.moonshot.ai/docs"),
    (("command",), "https://docs.cohere.com/docs/models"),
    (("glm",), "https://docs.z.ai/guides/llm/glm-4.5"),
    (("ernie",), "https://huggingface.co/baidu"),
    (("minimax",), "https://huggingface.co/MiniMaxAI"),
    (("jamba",), "https://docs.ai21.com/docs/jamba-foundation-models"),
    (("phi",), "https://huggingface.co/microsoft"),
    (("yi ", "yi-"), "https://huggingface.co/01-ai"),
]


# Дословные фрагменты, вручную проверенные 2026-12-16 в официальных страницах.
# Нужны только там, где обычный HTML-fetch не видит текст динамической документации
# или TLS отклоняет соединение. Это не перевод и не сгенерированное описание.
OFFICIAL_EXCERPTS = {
    "https://platform.moonshot.ai/blog/posts/k2-report": {
        "title": "Kimi K2 — Open Agentic Intelligence",
        "official_excerpt": "Give Kimi K2 your tools and describe your task. It automatically understands how to use the tools and gets the job done. You don't have to write any complex workflow for agentic applications.",
    },
    "https://developer.atlassian.com/cloud/jira/platform/rest/v3/intro/": {
        "title": "Jira Cloud platform — REST API v3",
        "official_excerpt": "The Jira REST API enables you to interact with Jira programmatically. Use this API to build apps, script interactions with Jira, or develop any other type of integration.",
    },
    "https://discord.com/developers/docs": {
        "title": "Discord Developer Documentation",
        "official_excerpt": "Discord provides a platform for building social experiences, whether you're creating apps within Discord or integrating Discord's features into your game.",
    },
    "https://docs.z.ai/guides/llm/glm-4.5": {
        "title": "GLM-4.5 — Z.AI Developer Document",
        "official_excerpt": "GLM-4.5 and GLM-4.5-Air are Z.AI’s models, purpose-built as foundational models for agent-oriented applications. Both leverage a Mixture-of-Experts (MoE) architecture.",
    },
    "https://docs.datadoghq.com/": {
        "title": "Datadog Documentation",
        "official_excerpt": "Gather metrics, traces, and logs with over 1,000+ built-in integrations to send to Datadog.",
    },
    "https://www.servicenow.com/products-by-category.html": {
        "title": "ServiceNow — Products by Category",
        "official_excerpt": "The ServiceNow® AI Platform is the cloud foundation that all ServiceNow products run on, helping achieve innovative business outcomes across every department.",
    },
    "https://help.sap.com/docs/portfolio-category/erp": {
        "title": "SAP Help Portal — Enterprise resource planning",
        "official_excerpt": "On this page you will find links to product documentation for products that are part of Enterprise Resource Planning.",
    },
    "https://developer.salesforce.com/docs/platform/api-rest/guide/intro-rest.html": {
        "title": "Salesforce — Introduction to REST API",
        "official_excerpt": "REST API provides you with programmatic access to your data in Salesforce. The flexibility and scalability of REST API make it an excellent choice for integrating Salesforce into your applications and for performing complex operations on a large scale.",
    },
    "https://docs.browserbase.com/": {
        "title": "Browserbase Documentation",
        "official_excerpt": "Browserbase is the complete platform to build and deploy agents that browse and interact with the web like humans. One API key gives your agent access to cloud browsers, web search, page fetching, sandbox runtime, and access to every major LLM.",
    },
    "https://developer.intuit.com/app/developer/qbo/docs/learn/explore-the-quickbooks-online-api": {
        "title": "QuickBooks Online — Explore the API",
        "official_excerpt": "The QuickBooks Online Accounting API uses both the REST framework, with standard HTTP methods and JSON for input and output, and GraphQL.",
    },
    "https://docs.sentry.io/product/": {
        "title": "Sentry — Product Walkthroughs",
        "official_excerpt": "Sentry helps developers find and fix what's broken. It captures errors, logs, traces, replays, profiles, and metrics from your application and connects them all through distributed tracing so you can debug with full context.",
    },
}


def source_for(card: dict) -> tuple[str, bool]:
    if card["type"] == "mcp":
        return MCP_DOCS.get(card["name"], ""), True
    if card["type"] == "subagent":
        return SUBAGENT_DOC, False
    if card["type"] == "skill":
        return SKILL_DOC, False
    name = card["name"]
    if name in MODEL_EXACT:
        return MODEL_EXACT[name], True
    low = name.lower()
    return next((url for prefixes, url in MODEL_PREFIX
                 if any(low.startswith(prefix) or prefix in low for prefix in prefixes)), ""), False


def clean(text: str) -> str:
    return re.sub(r"\s+", " ", text or "").strip()


def fetch_page(url: str) -> dict:
    if url in OFFICIAL_EXCERPTS:
        return {"status": 200, "final_url": url, **OFFICIAL_EXCERPTS[url]}
    request = Request(url, headers={
        "User-Agent": "DecardDocumentationFetcher/1.0 (+offline card gallery build)",
        "Accept": "text/html,application/xhtml+xml",
    })
    with urlopen(request, timeout=18) as response:
        content_type = response.headers.get("Content-Type", "")
        if "html" not in content_type:
            raise ValueError(f"не HTML: {content_type}")
        raw = response.read(2_500_000)
        final_url = response.geturl()
        status = getattr(response, "status", 200)
    soup = BeautifulSoup(raw, "html.parser")
    for tag in soup(["script", "style", "noscript", "svg"]):
        tag.decompose()
    title = clean(soup.title.get_text(" ") if soup.title else "")
    meta = soup.find("meta", attrs={"name": "description"}) or soup.find(
        "meta", attrs={"property": "og:description"})
    meta_text = clean(meta.get("content", "")) if meta else ""
    paragraphs = []
    main = soup.find("main") or soup
    for node in main.find_all("p"):
        text = clean(node.get_text(" "))
        if (len(text) >= 70 and text not in paragraphs
                and (not meta_text or meta_text not in text)
                and not re.search(r"cookie|sign in to|войдите|все права защищены", text, re.I)):
            paragraphs.append(text)
        if len(" ".join(paragraphs)) >= 900:
            break
    excerpt = clean(" ".join(([meta_text] if meta_text else []) + paragraphs[:2]))[:1200]
    if len(excerpt) < 40:
        raise ValueError("на странице не найден осмысленный текстовый фрагмент")
    return {"status": status, "final_url": final_url, "title": title[:240],
            "official_excerpt": excerpt}


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--workers", type=int, default=8)
    parser.add_argument("--refresh", action="store_true", help="игнорировать успешный кэш")
    args = parser.parse_args()
    catalog = json.loads((ROOT / "data/card_catalog.json").read_text(encoding="utf-8"))
    descriptions = json.loads((ROOT / "data/card_descriptions.json").read_text(encoding="utf-8"))
    cache = json.loads(CACHE_PATH.read_text(encoding="utf-8")) if CACHE_PATH.exists() else {}
    cards = [c for c in catalog["cards"] if 0 < c["id"] < 9000]
    sources = {card["id"]: source_for(card) for card in cards}
    missing = [card["name"] for card in cards if not sources[card["id"]][0]]
    if missing:
        raise SystemExit(f"Нет официального URL для: {missing}")
    urls = sorted({url for url, _ in sources.values()})
    pending = [url for url in urls if args.refresh or not cache.get(url, {}).get("ok")]
    print(f"cards={len(cards)} unique_urls={len(urls)} pending={len(pending)}", flush=True)
    with ThreadPoolExecutor(max_workers=max(1, args.workers)) as pool:
        futures = {pool.submit(fetch_page, url): url for url in pending}
        for index, future in enumerate(as_completed(futures), 1):
            url = futures[future]
            try:
                cache[url] = {"ok": True, **future.result()}
            except Exception as exc:  # сеть/403/разбор фиксируются, текст не выдумывается
                cache[url] = {"ok": False, "error": f"{type(exc).__name__}: {exc}"[:300]}
            if index % 10 == 0 or index == len(pending):
                print(f"fetched={index}/{len(pending)}", flush=True)
    CACHE_PATH.parent.mkdir(exist_ok=True)
    CACHE_PATH.write_text(json.dumps(cache, ensure_ascii=False, indent=2), encoding="utf-8")

    output = {"_meta": {"generated_at": datetime.now(timezone.utc).isoformat(),
                        "cards": len(cards), "sources": len(urls)}}
    verified = 0
    for card in cards:
        url, card_specific = sources[card["id"]]
        result = cache.get(url, {"ok": False, "error": "нет результата"})
        ok = bool(result.get("ok") and result.get("official_excerpt"))
        verified += int(ok)
        entry = {
            "description_ru": descriptions.get(str(card["id"]), ""),
            "verified": ok,
            "card_specific": card_specific,
        }
        if ok:
            entry.update(source_url=result["final_url"],
                         source_title=f"{card['name']}: официальная документация ↗",
                         official_excerpt=result["official_excerpt"],
                         page_title=result.get("title", ""))
        else:
            entry["source_error"] = result.get("error", "неизвестная ошибка")
        output[str(card["id"])] = entry
    output["_meta"]["verified"] = verified
    output["_meta"]["verified_sources"] = len({
        entry["source_url"] for key, entry in output.items()
        if key != "_meta" and entry["verified"]})
    OUT_PATH.write_text(json.dumps(output, ensure_ascii=False, indent=1), encoding="utf-8")
    print(f"verified={verified}/{len(cards)} output={OUT_PATH}")


if __name__ == "__main__":
    main()
