# -*- coding: utf-8 -*-
"""Генератор data/card_links.json — ссылки «установить/подробнее» для галереи.
model: страница вендора (API-модели) или org на Hugging Face (open-weights).
mcp: официальный сайт продукта для известных инструментов, иначе —
каталог reference-серверов modelcontextprotocol/servers или честный поиск.
subagent/skill: документация Anthropic по субагентам/навыкам как «подробнее».
Проверяйте правки вручную: это навигационные ссылки, не источник истины.
"""
import io, json

CAT = json.load(io.open("data/card_catalog.json", encoding="utf-8"))

HF = "https://huggingface.co/"
MODEL_LINKS = [
    (("gpt", "chatgpt", "o1", "o3", "o4"), "https://platform.openai.com/"),
    (("claude",), "https://www.anthropic.com/claude"),
    (("gemini",), "https://ai.google.dev/"),
    (("llama",), HF + "meta-llama"),
    (("deepseek",), "https://www.deepseek.com/"),
    (("mistral", "mixtral", "codestral", "magistral"), "https://mistral.ai/"),
    (("grok",), "https://x.ai/"),
    (("qwen",), HF + "Qwen"),
    (("kimi",), "https://platform.moonshot.ai/"),
    (("command",), "https://cohere.com/"),
    (("glm",), HF + "zai-org"),
    (("ernie",), HF + "baidu"),
    (("minimax",), HF + "MiniMaxAI"),
    (("jamba",), "https://www.ai21.com/"),
    (("phi",), HF + "microsoft"),
    (("yi ", "yi-"), HF + "01-ai"),
]
MCP_LINKS = {
    "github": "https://github.com/",
    "slack": "https://slack.com/",
    "notion": "https://www.notion.so/",
    "jira": "https://www.atlassian.com/software/jira",
    "linear": "https://linear.app/",
    "gmail": "https://mail.google.com/",
    "calendar": "https://calendar.google.com/",
    "google drive": "https://drive.google.com/",
    "redis": "https://redis.io/",
    "postgresql": "https://www.postgresql.org/",
    "sqlite": "https://www.sqlite.org/",
    "docker": "https://www.docker.com/",
    "aws": "https://aws.amazon.com/",
    "puppeteer": "https://pptr.dev/",
    "playwright": "https://playwright.dev/",
    "brave search": "https://brave.com/search/",
    "pinecone": "https://www.pinecone.io/",
    "kubernetes": "https://kubernetes.io/",
    "terraform": "https://www.terraform.io/",
    "snowflake": "https://www.snowflake.com/",
    "stripe": "https://stripe.com/",
    "figma": "https://www.figma.com/",
    "vercel": "https://vercel.com/",
    "cloudflare": "https://www.cloudflare.com/",
    "supabase": "https://supabase.com/",
    "firebase": "https://firebase.google.com/",
    "mongodb": "https://www.mongodb.com/",
    "mysql": "https://www.mysql.com/",
    "elasticsearch": "https://www.elastic.co/",
    "kafka": "https://kafka.apache.org/",
    "rabbitmq": "https://www.rabbitmq.com/",
    "nginx": "https://nginx.org/",
    "grafana": "https://grafana.com/",
    "sentry": "https://sentry.io/",
    "datadog": "https://www.datadoghq.com/",
    "gitlab": "https://about.gitlab.com/",
    "bitbucket": "https://bitbucket.org/",
    "confluence": "https://www.atlassian.com/software/confluence",
    "trello": "https://trello.com/",
    "asana": "https://asana.com/",
    "clickup": "https://clickup.com/",
    "discord": "https://discord.com/",
    "telegram": "https://telegram.org/",
    "whatsapp": "https://www.whatsapp.com/",
    "zoom": "https://zoom.us/",
    "shopify": "https://www.shopify.com/",
    "wordpress": "https://wordpress.org/",
    "salesforce": "https://www.salesforce.com/",
    "hubspot": "https://www.hubspot.com/",
    "zendesk": "https://www.zendesk.com/",
    "twilio": "https://www.twilio.com/",
    "sendgrid": "https://sendgrid.com/",
    "paypal": "https://www.paypal.com/",
    "openai": "https://platform.openai.com/",
    "anthropic": "https://www.anthropic.com/",
    "hugging face": "https://huggingface.co/",
    "replicate": "https://replicate.com/",
    "github actions": "https://github.com/features/actions",
}
REF_REPO = "https://github.com/modelcontextprotocol/servers"
SUBAGENT_DOC = "https://docs.anthropic.com/en/docs/claude-code/sub-agents"
SKILL_DOC = "https://www.anthropic.com/news/skills"

def search_url(name, extra):
    from urllib.parse import quote
    return "https://www.google.com/search?q=" + quote(f"{name} {extra}")

out = {}
for c in CAT["cards"]:
    cid, name, t = c["id"], c["name"], c["type"]
    low = name.lower()
    if t == "model":
        url = next((u for keys, u in MODEL_LINKS
                    if any(low.startswith(k) or k in low for k in keys)), None)
        out[str(cid)] = {"url": url or search_url(name, "модель API доступ"),
                         "label": "Открыть у вендора ↗" if url
                                  else "Найти как подключить ↗"}
    elif t == "mcp":
        url = MCP_LINKS.get(low)
        if url:
            out[str(cid)] = {"url": url, "label": "Сайт инструмента ↗"}
        else:
            out[str(cid)] = {"url": REF_REPO,
                             "label": "MCP-серверы (каталог) ↗"}
    elif t == "subagent":
        out[str(cid)] = {"url": SUBAGENT_DOC, "label": "Про субагентов ↗"}
    elif t == "skill":
        out[str(cid)] = {"url": SKILL_DOC, "label": "Про навыки агента ↗"}

json.dump(out, io.open("data/card_links.json", "w", encoding="utf-8"),
          ensure_ascii=False, indent=1)
vendored = sum(1 for v in out.values() if "google.com/search" not in v["url"])
print(f"ссылок: {len(out)}, прямых: {vendored}")
