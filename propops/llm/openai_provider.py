"""The production path. Deliberately thin: build prompt, call, parse, no cleverness.

If the response is not valid JSON of the right shape, this raises. It does not try to
repair the output. A provider that quietly patches up bad model output is a provider
that hides a problem you need to see in the fallback rate.
"""

from __future__ import annotations

import json

import requests

from propops.config import ROOT, Settings
from propops.llm.base import Provider
from propops.schemas import EnquiryIn, ProviderResult, Triage


class LLMProvider(Provider):
    name = "llm"

    def __init__(self, settings: Settings) -> None:
        if not settings.llm_api_key:
            raise RuntimeError("LLMProvider needs llm_api_key; use RulesProvider offline")
        self.settings = settings
        self._template = (ROOT / "prompts" / f"{settings.prompt_version}.txt").read_text()

    def build_prompt(self, enquiry: EnquiryIn) -> str:
        text = (
            f"From: {enquiry.tenant_name} <{enquiry.tenant_email}>\n"
            f"Property: {enquiry.property_address}\n"
            f"Subject: {enquiry.subject}\n\n{enquiry.body}"
        )
        return self._template.replace("{enquiry}", text)

    def triage(self, enquiry: EnquiryIn) -> ProviderResult:
        response = requests.post(
            f"{self.settings.llm_base_url}/chat/completions",
            headers={"Authorization": f"Bearer {self.settings.llm_api_key}"},
            json={
                "model": self.settings.llm_model,
                "messages": [{"role": "user", "content": self.build_prompt(enquiry)}],
                "response_format": {"type": "json_object"},
                "temperature": 0,
            },
            timeout=self.settings.llm_timeout_seconds,
        )
        response.raise_for_status()
        raw = response.json()["choices"][0]["message"]["content"]
        # Pydantic validates the shape. A missing or out-of-range field raises here,
        # which is what we want: it becomes a fallback, not a silent bad triage.
        return ProviderResult(triage=Triage.model_validate(json.loads(raw)), raw_response=raw)
