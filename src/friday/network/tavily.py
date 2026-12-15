"""Request construction for the basic Tavily Search endpoint."""

import json

from friday.network.assessment import category

DOMAIN = "api.tavily.com"
ENDPOINT = f"https://{DOMAIN}/search"


def search_body(query):
    news = category(query) == "news"
    payload = {
        "query": query, "search_depth": "basic", "max_results": 5,
        "topic": "news" if news else "general", "include_answer": False,
        "include_raw_content": False, "include_images": False, "auto_parameters": False,
        "include_usage": True, "include_published_date": True,
    }
    if news:
        payload["time_range"] = "week"
    return json.dumps(payload, ensure_ascii=False)
