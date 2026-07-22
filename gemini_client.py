# gemini_client.py
"""
Centralized Gemini API client for Brain OS.
Handles automatic model discovery, rate limiting, error handling, and direct REST communication to prevent SDK warnings.
"""

import os
import json
import time
import requests
from typing import Optional, Dict, Any, List
from dataclasses import dataclass
from functools import wraps

@dataclass
class GeminiResponse:
    content: str
    model: str
    usage: Optional[Dict[str, Any]] = None
    error: Optional[str] = None
    
    @property
    def is_success(self) -> bool:
        return self.error is None

def rate_limit(max_calls_per_minute: int = 4):
    """
    Decorator for rate limiting API calls.
    Ensures that calls to the wrapped function respect a minimum time interval.
    """
    min_interval = 60.0 / max_calls_per_minute
    last_called = [0.0]
    
    def decorator(func):
        @wraps(func)
        def wrapper(*args, **kwargs):
            elapsed = time.time() - last_called[0]
            left_to_wait = min_interval - elapsed
            if left_to_wait > 0:
                time.sleep(left_to_wait)
            ret = func(*args, **kwargs)
            last_called[0] = time.time()
            return ret
        return wrapper
    return decorator

class GeminiClient:
    def __init__(self, api_key: Optional[str] = None):
        self.api_key = api_key or os.environ.get("GEMINI_API_KEY")
        self.base_url = "https://generativelanguage.googleapis.com"
        self._cached_model = None

    @property
    def has_key(self) -> bool:
        return bool(self.api_key)

    def discover_best_model(self) -> str:
        """
        Queries Google's /v1/models endpoint to identify the highest active, 
        non-deprecated Flash model on this key. Falls back to gemini-3.5-flash if list query fails.
        """
        if self._cached_model:
            return self._cached_model
            
        if not self.api_key:
            return "models/gemini-3.5-flash"  # Sensible default
            
        try:
            url = f"{self.base_url}/v1/models?key={self.api_key}"
            response = requests.get(url, timeout=10)
            if response.status_code == 200:
                data = response.json()
                models = [m["name"] for m in data.get("models", [])]
                
                # We want modern Flash models: 3.5-flash, 3.6-flash, or 2.5-flash.
                # Avoid legacy models/gemini-1.5-flash or models/gemini-2.0-flash which are retired.
                target_models = [
                    "models/gemini-3.6-flash",
                    "models/gemini-3.5-flash",
                    "models/gemini-2.5-flash"
                ]
                for target in target_models:
                    if target in models:
                        self._cached_model = target
                        return target
                        
                # If no perfect target matched, look for any flash model that isn't legacy 1.5/2.0
                flash_models = [m for m in models if "flash" in m and not any(v in m for v in ["1.5", "2.0"])]
                if flash_models:
                    best_flash = sorted(flash_models)[-1]
                    self._cached_model = best_flash
                    return best_flash
        except Exception:
            pass
            
        # Fallback to the working 3.5-flash standard
        self._cached_model = "models/gemini-3.5-flash"
        return self._cached_model

    @rate_limit(max_calls_per_minute=4)
    def generate_content(self, prompt: str, system_instruction: Optional[str] = None, model: Optional[str] = None) -> GeminiResponse:
        """
        Sends a POST request to Google's v1beta generateContent REST API.
        Handles rate limits, system instructions, and error payloads elegantly.
        """
        if not self.api_key:
            return GeminiResponse(
                content="",
                model="",
                error="GEMINI_API_KEY environment variable is not set."
            )
            
        active_model = model or self.discover_best_model()
        url = f"{self.base_url}/v1beta/{active_model}:generateContent?key={self.api_key}"
        headers = {"Content-Type": "application/json"}
        
        # Build payload
        payload: Dict[str, Any] = {
            "contents": [
                {
                    "parts": [{"text": prompt}]
                }
            ],
            "generationConfig": {
                "temperature": 0.2,
                "topP": 0.95
            }
        }
        
        if system_instruction:
            payload["systemInstruction"] = {
                "parts": [{"text": system_instruction}]
            }
            
        try:
            response = requests.post(url, headers=headers, json=payload, timeout=45)
            if response.status_code == 200:
                res_data = response.json()
                try:
                    text_content = res_data["candidates"][0]["content"]["parts"][0]["text"]
                    usage = res_data.get("usageMetadata", {})
                    return GeminiResponse(content=text_content, model=active_model, usage=usage)
                except (KeyError, IndexError):
                    return GeminiResponse(
                        content="",
                        model=active_model,
                        error=f"Unexpected JSON structure in API response: {json.dumps(res_data)}"
                    )
            else:
                return GeminiResponse(
                    content="",
                    model=active_model,
                    error=f"HTTP {response.status_code}: {response.text}"
                )
        except requests.exceptions.RequestException as e:
            return GeminiResponse(
                content="",
                model=active_model,
                error=f"Network request failed: {str(e)}"
            )

if __name__ == "__main__":
    print("--- Dynamic Gemini Client Preflight Check ---")
    client = GeminiClient()
    if not client.has_key:
        print("[WARN] GEMINI_API_KEY is not loaded. Preflight skipped.")
    else:
        print("[*] Key detected. Running dynamic model discovery...")
        best = client.discover_best_model()
        print(f"[*] Success! Unified client mapped to active model: {best}")
        
        print("[*] Testing a 1-token query...")
        res = client.generate_content(prompt="Hi", system_instruction="Answer with a single word.")
        if res.is_success:
            print(f"[*] Response content: '{res.content.strip()}' (via {res.model})")
        else:
            print(f"[!] API Failed: {res.error}")
