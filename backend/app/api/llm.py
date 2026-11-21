import os
from typing import Literal

import httpx
from fastapi import APIRouter, HTTPException
from pydantic import BaseModel, Field


router = APIRouter(prefix="/api/llm", tags=["LLM"])


class ExplanationRequest(BaseModel):
    prompt: str = Field(min_length=3)
    context: dict = Field(default_factory=dict)
    provider: Literal["gemini", "openai", "ollama"] | None = None


class ExplanationResponse(BaseModel):
    provider: str
    text: str


@router.post("/explain", response_model=ExplanationResponse)
async def explain(request: ExplanationRequest):
    provider = (
        request.provider
        or os.getenv("LLM_PROVIDER", "ollama")
    ).lower()

    try:
        if provider == "openai":
            api_key = os.getenv("OPENAI_API_KEY")
            if not api_key:
                raise HTTPException(
                    status_code=503,
                    detail="OPENAI_API_KEY is not configured",
                )
            model = os.getenv("OPENAI_MODEL", "gpt-4o-mini")
            async with httpx.AsyncClient(timeout=60) as client:
                response = await client.post(
                    "https://api.openai.com/v1/chat/completions",
                    headers={"Authorization": f"Bearer {api_key}"},
                    json={
                        "model": model,
                        "messages": [
                            {
                                "role": "system",
                                "content": (
                                    "Explain only the supplied analytical "
                                    "results. Never invent values."
                                ),
                            },
                            {
                                "role": "user",
                                "content": (
                                    f"User prompt: {request.prompt}\n"
                                    f"Verified analysis context: "
                                    f"{request.context}"
                                ),
                            },
                        ],
                    },
                )
                response.raise_for_status()
                text = response.json()["choices"][0]["message"]["content"]

        elif provider == "gemini":
            api_key = os.getenv("GEMINI_API_KEY")
            if not api_key:
                raise HTTPException(
                    status_code=503,
                    detail="GEMINI_API_KEY is not configured",
                )
            model = os.getenv("GEMINI_MODEL", "gemini-1.5-flash")
            async with httpx.AsyncClient(timeout=60) as client:
                response = await client.post(
                    f"https://generativelanguage.googleapis.com/"
                    f"v1beta/models/{model}:generateContent",
                    params={"key": api_key},
                    json={
                        "contents": [{
                            "parts": [{
                                "text": (
                                    "Explain only these verified results. "
                                    "Never invent numbers.\n"
                                    f"Prompt: {request.prompt}\n"
                                    f"Context: {request.context}"
                                )
                            }]
                        }]
                    },
                )
                response.raise_for_status()
                text = (
                    response.json()["candidates"][0]["content"]["parts"][0]["text"]
                )

        elif provider == "ollama":
            base_url = os.getenv(
                "OLLAMA_BASE_URL",
                "http://127.0.0.1:11434",
            ).rstrip("/")
            model = os.getenv("OLLAMA_MODEL", "llama3.2")
            async with httpx.AsyncClient(timeout=60) as client:
                response = await client.post(
                    f"{base_url}/api/chat",
                    json={
                        "model": model,
                        "messages": [
                            {
                                "role": "system",
                                "content": (
                                    "Explain only supplied analytical "
                                    "results. Never invent numbers."
                                ),
                            },
                            {
                                "role": "user",
                                "content": (
                                    f"Prompt: {request.prompt}\n"
                                    f"Verified context: {request.context}"
                                ),
                            },
                        ],
                        "stream": False,
                    },
                )
                response.raise_for_status()
                text = response.json()["message"]["content"]

        else:
            raise HTTPException(status_code=400, detail="Unsupported LLM provider")

        return {"provider": provider, "text": text}
    except HTTPException:
        raise
    except httpx.HTTPError as exc:
        raise HTTPException(
            status_code=502,
            detail=f"LLM provider request failed: {str(exc)}",
        )
