"""Provider-neutral web search interface with a Tavily implementation."""

import os
from typing import List, Optional, Protocol
from urllib.parse import urlsplit

import httpx
from pydantic import BaseModel, Field, HttpUrl, ValidationError

TAVILY_SEARCH_URL = "https://api.tavily.com/search"
TAVILY_TIMEOUT_SECONDS = 20.0
MAX_RESULTS = 3
MAX_EXCERPT_LENGTH = 1200
USER_AGENT = "ProductTrustApp/0.1"


class WebSearchError(Exception):
    """Raised when a configured web search provider cannot return results."""


class WebSearchResult(BaseModel):
    title: str = Field(min_length=1)
    url: HttpUrl
    content: str = Field(min_length=1, max_length=MAX_EXCERPT_LENGTH)


class WebSearchResponse(BaseModel):
    answer: Optional[str] = None
    results: List[WebSearchResult]


class WebSearchProvider(Protocol):
    async def search(self, query: str) -> WebSearchResponse:
        """Return source-linked snippets for a query."""


class TavilySearchProvider:
    """Tavily search, using keyless mode unless an API key is configured."""

    def __init__(
        self,
        api_key: Optional[str] = None,
        client: Optional[httpx.AsyncClient] = None,
    ) -> None:
        configured_key = api_key if api_key is not None else os.environ.get("TAVILY_API_KEY")
        self.api_key = configured_key.strip() if configured_key else None
        self.client = client

    async def search(self, query: str) -> WebSearchResponse:
        if not query.strip():
            return []

        payload = {
            "query": query,
            "search_depth": "basic",
            "max_results": MAX_RESULTS,
            "include_answer": "advanced",
            "include_raw_content": "markdown",
            "include_published_date": True,
            "country": "germany",
            "language": "de",
            "safe_search": True,
        }
        headers = {
            "User-Agent": USER_AGENT,
            "Content-Type": "application/json",
        }
        if self.api_key:
            headers["Authorization"] = f"Bearer {self.api_key}"
        else:
            headers["X-Tavily-Access-Mode"] = "keyless"

        if self.client is not None:
            response_payload = await self._request(
                self.client,
                payload,
                headers,
                keyless=not bool(self.api_key),
            )
        else:
            async with httpx.AsyncClient(
                timeout=httpx.Timeout(TAVILY_TIMEOUT_SECONDS)
            ) as client:
                response_payload = await self._request(
                    client,
                    payload,
                    headers,
                    keyless=not bool(self.api_key),
                )

        results = response_payload.get("results")
        if not isinstance(results, list):
            raise WebSearchError("Tavily returned an invalid search response.")

        normalized: List[WebSearchResult] = []
        for item in results[:MAX_RESULTS]:
            if not isinstance(item, dict):
                raise WebSearchError("Tavily returned an invalid search result.")
            title = item.get("title")
            source_url = item.get("url")
            content = item.get("content")
            if not isinstance(content, str) or not content.strip():
                raw_content = item.get("raw_content")
                content = raw_content if isinstance(raw_content, str) else ""
            if not isinstance(title, str) or not isinstance(source_url, str):
                continue
            parsed_url = urlsplit(source_url)
            if (
                parsed_url.scheme not in ("http", "https")
                or not parsed_url.hostname
                or parsed_url.username is not None
                or parsed_url.password is not None
            ):
                continue
            excerpt = " ".join(content.split())[:MAX_EXCERPT_LENGTH]
            if not excerpt:
                continue
            try:
                normalized.append(
                    WebSearchResult(
                        title=title.strip(),
                        url=source_url,
                        content=excerpt,
                    )
                )
            except ValidationError:
                continue
        answer = response_payload.get("answer")
        return WebSearchResponse(
            answer=answer.strip() if isinstance(answer, str) and answer.strip() else None,
            results=normalized,
        )

    @staticmethod
    async def _request(
        client: httpx.AsyncClient,
        payload: dict,
        headers: dict,
        keyless: bool,
    ) -> dict:
        try:
            response = await client.post(
                TAVILY_SEARCH_URL,
                json=payload,
                headers=headers,
            )
            response.raise_for_status()
        except httpx.TimeoutException as exc:
            raise WebSearchError("Tavily search timed out.") from exc
        except httpx.HTTPStatusError as exc:
            if exc.response.status_code == 401 and keyless:
                raise WebSearchError(
                    "Tavily rejected keyless access (HTTP 401); set a valid "
                    "TAVILY_API_KEY."
                ) from exc
            if exc.response.status_code == 401:
                raise WebSearchError(
                    "Tavily rejected TAVILY_API_KEY (HTTP 401). Check the key in "
                    "your Tavily account and restart the app."
                ) from exc
            if exc.response.status_code == 429 and keyless:
                raise WebSearchError(
                    "Tavily keyless search is rate-limited (HTTP 429); "
                    "set TAVILY_API_KEY and retry."
                ) from exc
            if exc.response.status_code == 429:
                raise WebSearchError(
                    "Tavily is rate-limiting requests (HTTP 429); retry later."
                ) from exc
            raise WebSearchError(
                f"Tavily returned HTTP {exc.response.status_code}."
            ) from exc
        except httpx.RequestError as exc:
            raise WebSearchError("Tavily search is currently unreachable.") from exc

        try:
            response_payload = response.json()
        except ValueError as exc:
            raise WebSearchError("Tavily returned invalid JSON.") from exc
        if not isinstance(response_payload, dict):
            raise WebSearchError("Tavily returned an invalid search response.")
        return response_payload
