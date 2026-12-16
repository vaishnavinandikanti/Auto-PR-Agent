"""One tiny interface over three providers: gemini, groq, fake.

Every provider gets (system_prompt, messages) and returns a string that should
contain ONE JSON object. Using plain JSON keeps the agent provider-agnostic.
"""
import json
import re
from typing import Dict, List, Optional

from agent.config import env


def parse_json(text: str) -> Optional[Dict]:
    """Pull the first JSON object out of a model reply (handles ``` fences)."""
    text = re.sub(r"```(?:json)?", "", text or "")
    start = text.find("{")
    while start != -1:
        depth, in_str, esc = 0, False, False
        for i in range(start, len(text)):
            ch = text[i]
            if in_str:
                esc = (ch == "\\") and not esc
                if ch == '"' and not esc:
                    in_str = False
                continue
            if ch == '"':
                in_str = True
            elif ch == "{":
                depth += 1
            elif ch == "}":
                depth -= 1
                if depth == 0:
                    try:
                        return json.loads(text[start:i + 1])
                    except ValueError:
                        break
        start = text.find("{", start + 1)
    return None


class GeminiLLM:
    def __init__(self):
        from google import genai

        self.client = genai.Client(api_key=env("GEMINI_API_KEY"))
        self.model = env("GEMINI_MODEL", "gemini-2.5-flash")

    def chat(self, system: str, messages: List[Dict]) -> str:
        from google.genai import types

        transcript = "\n\n".join("%s:\n%s" % (m["role"].upper(), m["content"]) for m in messages)
        resp = self.client.models.generate_content(
            model=self.model,
            contents=transcript,
            config=types.GenerateContentConfig(
                system_instruction=system, temperature=0,
                response_mime_type="application/json"),
        )
        return resp.text or ""


class GroqLLM:
    def __init__(self):
        from groq import Groq

        self.client = Groq(api_key=env("GROQ_API_KEY"))
        self.model = env("GROQ_MODEL", "llama-3.3-70b-versatile")

    def chat(self, system: str, messages: List[Dict]) -> str:
        resp = self.client.chat.completions.create(
            model=self.model, temperature=0,
            response_format={"type": "json_object"},
            messages=[{"role": "system", "content": system}] + messages,
        )
        return resp.choices[0].message.content or ""


def get_llm(provider: str = ""):
    provider = (provider or env("LLM_PROVIDER", "fake")).lower()
    if provider == "gemini":
        return GeminiLLM()
    if provider == "groq":
        return GroqLLM()
    if provider == "fake":
        from agent.fake_llm import FakeLLM

        return FakeLLM()
    raise ValueError("unknown LLM_PROVIDER: %s" % provider)
