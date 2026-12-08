import os
import requests


import os
import requests


def generate_ai_response(prompt):
    account_id = os.getenv("CLOUDFLARE_ACCOUNT_ID")
    token = os.getenv("CLOUDFLARE_API_TOKEN")

    if not account_id or not token:
        raise ValueError("Cloudflare credentials are missing")

    url = (
        f"https://api.cloudflare.com/client/v4/accounts/"
        f"{account_id}/ai/run/@cf/google/gemma-4-26b-a4b-it"
    )

    try:
        response = requests.post(
            url,
            headers={
                "Authorization": f"Bearer {token}",
                "Content-Type": "application/json",
            },
            json={
                "messages": [
                    {
                        "role": "system",
                        "content": (
                            "Ты AI-помощник службы поддержки. "
                            "Отвечай кратко, вежливо и по существу."
                        ),
                    },
                    {
                        "role": "user",
                        "content": prompt,
                    },
                ],
                "max_tokens": 100,
                "temperature": 0.3,
                "chat_template_kwargs": {
                    "enable_thinking": False
                },
            },
            timeout=30,
        )

        response.raise_for_status()
        data = response.json()

        if not data.get("success"):
            raise RuntimeError(
                f"Cloudflare API error: {data.get('errors')}"
            )

        result = data.get("result") or {}
        choices = result.get("choices") or []

        if not choices:
            raise RuntimeError(
                f"Unexpected AI response: {data}"
            )

        content = choices[0].get("message", {}).get("content")

        if not content:
            raise RuntimeError("AI returned empty content")

        return content.strip()

    except requests.RequestException as error:
        raise RuntimeError(
            f"Cloudflare connection error: {error}"
        ) from error
