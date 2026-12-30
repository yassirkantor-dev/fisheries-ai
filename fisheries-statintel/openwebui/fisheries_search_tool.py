import json

import requests
from pydantic import BaseModel, Field


class Tools:
    class Valves(BaseModel):
        WEBHOOK_URL: str = Field(
            default="http://fisheries-n8n:5678/webhook/fisheries-search-agent",
            description="Internal n8n production webhook URL",
        )
        AUTH_TOKEN: str = Field(
            default="",
            description="Dedicated n8n Header Auth token, without the Bearer prefix",
        )
        TIMEOUT_SECONDS: int = Field(
            default=240,
            ge=10,
            le=300,
            description="Maximum time to wait for web search and local analysis",
        )

    def __init__(self):
        self.valves = self.Valves()

    def fisheries_search(
        self,
        question: str,
        scopes: list[str] | None = None,
    ) -> str:
        """
        Search fisheries and marine sources, Kaggle metadata, and the local StatIntel database.

        Use scopes from: global, southeast_asia, indonesia, west_java, law,
        journals, potential_methods. Leave scopes empty for automatic selection.
        """
        question = str(question).strip()
        if not question:
            raise ValueError("A fisheries search question is required")
        if not self.valves.AUTH_TOKEN:
            raise ValueError("Configure the dedicated n8n search webhook token in Tool Valves")

        response = requests.post(
            self.valves.WEBHOOK_URL,
            headers={"Authorization": f"Bearer {self.valves.AUTH_TOKEN}"},
            json={"question": question[:200], "scopes": scopes or []},
            timeout=self.valves.TIMEOUT_SECONDS,
        )
        response.raise_for_status()
        result = response.json()
        if result.get("status") != "ok" or not result.get("answer"):
            raise RuntimeError("The fisheries search workflow returned an incomplete response")
        return json.dumps(result, ensure_ascii=False)
