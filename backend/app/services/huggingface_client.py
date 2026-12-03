"""Hugging Face Inference API integration.

Handles secure HF_TOKEN loading from .env, zero-shot BI entity extraction
via `urchade/gliner_medium-v2.1`, and structured JSON DAX / chart planning
via `deepseek-ai/DeepSeek-V3.2` on the HF Router OpenAI-compatible endpoint.
"""
from __future__ import annotations

import json
import os
import re
from pathlib import Path
from typing import Any

import httpx

try:
    from dotenv import find_dotenv, load_dotenv

    _ENV_CANDIDATE = Path(__file__).resolve().parents[3] / ".env"
    if _ENV_CANDIDATE.exists():
        load_dotenv(_ENV_CANDIDATE, override=False)
    else:
        found = find_dotenv(usecwd=True)
        if found:
            load_dotenv(found, override=False)
except ImportError:
    pass


class HuggingFaceClient:
    gliner_model = "urchade/gliner_medium-v2.1"
    dax_model = "deepseek-ai/DeepSeek-V3.2"

    def __init__(self, timeout: int = 45):
        self.timeout = timeout
        self.base_url = os.getenv("HF_INFERENCE_BASE_URL", "https://router.huggingface.co").rstrip("/")
        self.gliner_url = os.getenv("HF_GLINER_URL", "").strip()

    @property
    def token(self) -> str:
        return os.getenv("HF_TOKEN", "").strip()

    @property
    def configured(self) -> bool:
        tok = self.token
        return bool(tok) and tok != "hf_your_token_here"

    def _post(self, url: str, payload: dict[str, Any]) -> Any:
        if not self.configured:
            raise RuntimeError("HF_TOKEN is not configured")
        headers = {
            "Authorization": f"Bearer {self.token}",
            "Content-Type": "application/json",
            "Accept": "application/json",
        }
        with httpx.Client(timeout=self.timeout) as client:
            resp = client.post(url, headers=headers, json=payload)
            if resp.status_code >= 400:
                detail = resp.text.strip()
                try:
                    err_json = resp.json()
                    if isinstance(err_json, dict) and err_json.get("error"):
                        detail = str(err_json["error"])
                except Exception:
                    pass
                raise RuntimeError(f"HTTP {resp.status_code}: {detail[:240]}")
            return resp.json()

    def extract_entities(self, text: str, labels: list[str]) -> dict[str, Any]:
        """Run zero-shot NER with GLiNER on the user's BI prompt."""
        if not self.configured:
            return {
                "available": False,
                "entities": [],
                "model": self.gliner_model,
                "reason": "HF_TOKEN is not configured",
            }
        endpoint = self.gliner_url or f"{self.base_url}/hf-inference/models/{self.gliner_model}"
        try:
            data = self._post(endpoint, {"inputs": text, "parameters": {"labels": labels}})
            entities = data if isinstance(data, list) else data.get("entities", []) if isinstance(data, dict) else []
            normalized = []
            for item in entities:
                if not isinstance(item, dict):
                    continue
                value = item.get("text") or item.get("word") or item.get("entity_group")
                label = item.get("label") or item.get("entity_group")
                if value and label:
                    normalized.append({
                        "text": str(value).strip(),
                        "label": str(label).strip(),
                        "score": round(float(item.get("score", 0) or 0), 4),
                    })
            return {
                "available": True,
                "entities": normalized,
                "model": self.gliner_model,
                "raw": data,
            }
        except Exception as exc:
            return {
                "available": False,
                "entities": [],
                "model": self.gliner_model,
                "reason": str(exc),
            }

    def generate_json_with_meta(
        self,
        system: str,
        user: str,
        schema: dict[str, Any] | None = None,
        max_tokens: int = 2000,
    ) -> dict[str, Any]:
        """Call DeepSeek-V3.2 with strict JSON enforcement + repair and return provenance metadata."""
        if not self.configured:
            return {"available": False, "data": None, "model": self.dax_model, "reason": "HF_TOKEN is not configured"}

        messages = [
            {"role": "system", "content": system},
            {"role": "user", "content": user},
        ]
        payload: dict[str, Any] = {
            "model": self.dax_model,
            "messages": messages,
            "temperature": 0.1,
            "max_tokens": max_tokens,
        }
        if schema:
            payload["response_format"] = {"type": "json_object"}

        url = f"{self.base_url}/v1/chat/completions"
        try:
            data = self._post(url, payload)
        except Exception as exc:
            err_msg = str(exc)
            # Retry once without response_format if provider dislikes json_object parameter
            if schema and "response_format" in err_msg.lower():
                payload.pop("response_format", None)
                try:
                    data = self._post(url, payload)
                except Exception as retry_exc:
                    return {"available": False, "data": None, "model": self.dax_model, "reason": str(retry_exc)}
            else:
                return {"available": False, "data": None, "model": self.dax_model, "reason": err_msg}

        try:
            content = data["choices"][0]["message"]["content"]
        except (KeyError, IndexError, TypeError) as exc:
            return {"available": False, "data": None, "model": self.dax_model, "reason": f"Malformed response: {exc}"}

        parsed = self._parse_json(content)
        if parsed is None:
            return {"available": False, "data": None, "model": self.dax_model, "reason": "Failed to parse JSON from model output"}
        return {"available": True, "data": parsed, "model": self.dax_model, "reason": None}

    def generate_json(self, system: str, user: str, schema: dict[str, Any] | None = None) -> dict[str, Any] | None:
        """Backwards-compatible JSON helper."""
        return self.generate_json_with_meta(system, user, schema=schema).get("data")

    @staticmethod
    def _parse_json(content: str) -> dict[str, Any] | None:
        if isinstance(content, dict):
            return content
        if not isinstance(content, str):
            return None

        # Remove reasoning tags (e.g., <think>...</think>) and markdown fences
        cleaned = re.sub(r"<think>.*?</think>", "", content, flags=re.S | re.I).strip()
        cleaned = re.sub(r"^```(?:json)?\s*|\s*```$", "", cleaned, flags=re.I | re.S).strip()

        for candidate in (cleaned,):
            try:
                value = json.loads(candidate)
                if isinstance(value, dict):
                    return value
            except json.JSONDecodeError:
                pass

        match = re.search(r"\{.*\}", cleaned, flags=re.S)
        if not match:
            return None

        snippet = match.group(0)
        # Repair trailing commas before } or ]
        repaired = re.sub(r",\s*([}\]])", r"\1", snippet)
        try:
            value = json.loads(repaired)
            return value if isinstance(value, dict) else None
        except json.JSONDecodeError:
            return None


hf_client = HuggingFaceClient()
