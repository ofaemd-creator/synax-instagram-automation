#!/usr/bin/env python3
"""
SYNAX 2.0 AI Instagram Caption & Hashtag Generator (`ai_caption.py`)
"""
import argparse
import json
import os
import urllib.request

SYNAX_AI_URL = os.environ.get("SYNAX_AI_URL", "https://chat.synaxcode.com/api.php")
SYNAX_AI_MODEL = os.environ.get("SYNAX_AI_MODEL", "synax-omni-ultra")


def generate_caption(topic: str, tone: str = "modern ve profesyonel", lang: str = "tr") -> str:
    prompt = (
        f"Instagram gönderisi için {tone} tonda, dikkat çekici ilk satırlı (hook), "
        f"okunaklı ve sonunda 8 ilgili hashtag içeren {lang.upper()} bir açıklama yaz.\nKonu: {topic}"
    )
    req = urllib.request.Request(
        SYNAX_AI_URL,
        data=json.dumps({
            "prompt": prompt,
            "user_model": SYNAX_AI_MODEL,
            "web_search": False,
            "stream": False,
            "guest_id": "synax_ig_caption_cli",
        }).encode("utf-8"),
        headers={"Content-Type": "application/json", "Origin": "https://chat.synaxcode.com"},
        method="POST",
    )
    with urllib.request.urlopen(req, timeout=30) as r:
        data = json.loads(r.read().decode("utf-8"))
        return str(data.get("reply") or "").strip()


def main() -> None:
    p = argparse.ArgumentParser(description="SYNAX 2.0 Instagram AI Caption Üretici")
    p.add_argument("topic", help="Gönderi konusu")
    p.add_argument("--tone", default="modern ve profesyonel")
    p.add_argument("--lang", default="tr")
    args = p.parse_args()
    print(generate_caption(args.topic, args.tone, args.lang))


if __name__ == "__main__":
    main()
