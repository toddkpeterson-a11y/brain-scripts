#!/usr/bin/env python3
"""
gemini_client.py - Direct REST API portal for Google Gemini
Version: 2.1 - Excludes omni/video models, defaults to gemini-3.5-flash.
"""

import os
import time
import json
import requests
from functools import wraps
from typing import Optional, List

def rate_limit(calls_per_minute: int = 4):
    def decorator(func):
        last_called = [0.0]
        @wraps(func)
        def wrapper(*args, **kwargs):
            now = time.time()
            elapsed = now - last_called[0]
            min_interval = 60.0 / calls_per_minute
            if elapsed < min_interval:
                time.sleep(min_interval - elapsed)
            last_called[0] = time.time()
            return func(*args, **kwargs)
        return wrapper
    return decorator

class GeminiClient:
    BASE_URL = "https://generativelanguage.googleapis.com/v1beta"

    def __init__(self, api_key: Optional[str] = None, model: Optional[str] = None):
        if api_key is None:
            api_key = os.environ.get("GEMINI_API_KEY")
            if not api_key:
                raise ValueError("GEMINI_API_KEY not set.")
        self.api_key = api_key
        self._model = model or self._discover_model()
        print(f"🔑 Gemini client initialized with model: {self._model}")

    def _discover_model(self) -> str:
        url = f"{self.BASE_URL}/models"
        params = {"key": self.api_key}
        try:
            r = requests.get(url, params=params, timeout=10)
            r.raise_for_status()
            candidates = []
            for m in r.json().get("models", []):
                name = m.get("name", "")
                if not name.startswith("models/gemini-") or "flash" not in name.lower():
                    continue
                lower = name.lower()
                if any(bad in lower for bad in ["omni", "video", "preview"]):
                    continue
                candidates.append(name)
            if not candidates:
                return "models/gemini-3.5-flash"
            candidates.sort(reverse=True)
            return candidates[0]
        except Exception as e:
            print(f"⚠️ Model discovery failed: {e}, using fallback.")
            return "models/gemini-3.5-flash"

    @rate_limit(4)
    def generate_content(self, prompt: str, temperature: float = 0.7, max_output_tokens: int = 2048) -> str:
        url = f"{self.BASE_URL}/{self._model}:generateContent"
        params = {"key": self.api_key}
        payload = {
            "contents": [{"parts": [{"text": prompt}]}],
            "generationConfig": {
                "temperature": temperature,
                "maxOutputTokens": max_output_tokens,
                "topP": 0.95,
                "topK": 40
            }
        }
        try:
            r = requests.post(url, params=params, json=payload, timeout=30)
            r.raise_for_status()
            data = r.json()
            candidates = data.get("candidates", [])
            if not candidates:
                raise Exception("No candidates returned.")
            content = candidates[0].get("content", {})
            parts = content.get("parts", [])
            if not parts:
                raise Exception(f"Blocked: {candidates[0].get('finishReason')}")
            text = parts[0].get("text", "").strip()
            if not text:
                raise Exception("Empty text response.")
            return text
        except Exception as e:
            raise Exception(f"API request failed: {e}")

    def test_connection(self) -> bool:
        try:
            return "OK" in self.generate_content("Just say 'OK'.")
        except Exception as e:
            print(f"Connection test failed: {e}")
            return False

    def list_available_models(self) -> List[str]:
        url = f"{self.BASE_URL}/models"
        params = {"key": self.api_key}
        try:
            r = requests.get(url, params=params, timeout=10)
            r.raise_for_status()
            return [m.get("name") for m in r.json().get("models", []) if m.get("name")]
        except Exception as e:
            print(f"Failed to list models: {e}")
            return []

if __name__ == "__main__":
    print("🧪 Testing Gemini client...")
    try:
        client = GeminiClient()
        if client.test_connection():
            print("✅ Connection test passed!")
        else:
            print("❌ Connection test failed.")
    except Exception as e:
        print(f"❌ Error: {e}")