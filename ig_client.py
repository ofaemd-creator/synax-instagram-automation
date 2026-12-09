#!/usr/bin/env python3
"""
SYNAX Instagram Graph API Client (`ig_client.py`)
Zero-dependency client for official Meta Instagram Graph API:
  - Photo Post publishing
  - Carousel publishing
  - Reels publishing
  - Insights reporting
  - Keyword-triggered Comment Auto-Reply
"""
import json
import os
import urllib.parse
import urllib.request
from typing import Any, Dict, List, Optional


class InstagramGraphClient:
    def __init__(
        self,
        access_token: Optional[str] = None,
        ig_account_id: Optional[str] = None,
        api_version: Optional[str] = None,
    ) -> None:
        self.access_token = (access_token or os.environ.get("IG_ACCESS_TOKEN", "")).strip()
        self.ig_account_id = (ig_account_id or os.environ.get("IG_ACCOUNT_ID", "")).strip()
        self.api_version = (api_version or os.environ.get("IG_API_VERSION", "v21.0")).strip()
        self.base_url = f"https://graph.facebook.com/{self.api_version}"

    def _require_auth(self) -> None:
        if not self.access_token or not self.ig_account_id:
            raise ValueError("IG_ACCESS_TOKEN ve IG_ACCOUNT_ID ayarlanmalıdır.")

    def _request(self, method: str, endpoint: str, params: Dict[str, Any]) -> Dict[str, Any]:
        self._require_auth()
        full_params = {**params, "access_token": self.access_token}
        url = f"{self.base_url}/{endpoint.lstrip('/')}"
        if method.upper() == "GET":
            url += "?" + urllib.parse.urlencode(full_params)
            req = urllib.request.Request(url, method="GET")
        else:
            data = urllib.parse.urlencode(full_params).encode("utf-8")
            req = urllib.request.Request(url, data=data, method="POST")
        with urllib.request.urlopen(req, timeout=30) as resp:
            return json.loads(resp.read().decode("utf-8"))

    def publish_photo(self, image_url: str, caption: str) -> Dict[str, Any]:
        container = self._request("POST", f"{self.ig_account_id}/media", {
            "image_url": image_url,
            "caption": caption[:2200],
        })
        creation_id = container.get("id")
        if not creation_id:
            raise RuntimeError(f"Container oluşturulamadı: {container}")
        return self._request("POST", f"{self.ig_account_id}/media_publish", {"creation_id": creation_id})

    def publish_reel(self, video_url: str, caption: str, share_to_feed: bool = True) -> Dict[str, Any]:
        container = self._request("POST", f"{self.ig_account_id}/media", {
            "media_type": "REELS",
            "video_url": video_url,
            "caption": caption[:2200],
            "share_to_feed": "true" if share_to_feed else "false",
        })
        creation_id = container.get("id")
        if not creation_id:
            raise RuntimeError(f"Reels container oluşturulamadı: {container}")
        return self._request("POST", f"{self.ig_account_id}/media_publish", {"creation_id": creation_id})

    def publish_carousel(self, image_urls: List[str], caption: str) -> Dict[str, Any]:
        if len(image_urls) < 2 or len(image_urls) > 10:
            raise ValueError("Carousel için 2 ile 10 arasında görsel URL gerekir.")
        child_ids: List[str] = []
        for u in image_urls:
            c = self._request("POST", f"{self.ig_account_id}/media", {
                "image_url": u,
                "is_carousel_item": "true",
            })
            if c.get("id"):
                child_ids.append(str(c["id"]))
        parent = self._request("POST", f"{self.ig_account_id}/media", {
            "media_type": "CAROUSEL",
            "children": ",".join(child_ids),
            "caption": caption[:2200],
        })
        return self._request("POST", f"{self.ig_account_id}/media_publish", {"creation_id": parent["id"]})

    def get_account_insights(self, metrics: str = "impressions,reach,profile_views", period: str = "day") -> Dict[str, Any]:
        return self._request("GET", f"{self.ig_account_id}/insights", {"metric": metrics, "period": period})

    def reply_to_comment(self, comment_id: str, message: str) -> Dict[str, Any]:
        return self._request("POST", f"{comment_id}/replies", {"message": message[:1000]})
