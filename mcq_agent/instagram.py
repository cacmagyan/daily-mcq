"""Instagram Graph API: carousel publishing, status checks, token refresh."""

from __future__ import annotations

import json
import os
import time

import requests


class InstagramError(RuntimeError):
    def __init__(self, message: str, code: int | None = None, subcode: int | None = None):
        super().__init__(message)
        self.code, self.subcode = code, subcode


TRANSIENT_CODES = {1, 2, 4, 17, 32, 341, 368, 613, 9004, 9007}


class Instagram:
    def __init__(self, host: str, version: str, token: str, user_id: str | None = None):
        if not token:
            raise InstagramError("IG_ACCESS_TOKEN is not set. Add it as a GitHub secret or in your .env file.")
        self.host = host
        self.base = f"https://{host}/{version}"
        self.token = token
        self._user_id = user_id or None
        self._alt_text_ok = True

    @classmethod
    def from_env(cls, ig_cfg: dict) -> "Instagram":
        return cls(
            host=ig_cfg.get("graph_host", "graph.instagram.com"),
            version=ig_cfg.get("api_version", "v26.0"),
            token="".join(os.environ.get("IG_ACCESS_TOKEN", "").split()),
            user_id=os.environ.get("IG_USER_ID", ""),
        )

    # ── low level ──────────────────────────────────────────
    def _redact(self, text) -> str:
        """Never let the token appear in logs (the repo is public)."""
        out = str(text)
        if self.token:
            out = out.replace(self.token, "***")
        return out

    def _call(self, method: str, path: str, **params) -> dict:
        params["access_token"] = self.token
        url = f"{self.base}/{path.lstrip('/')}"
        last = None
        for attempt in range(4):
            try:
                if method == "GET":
                    r = requests.get(url, params=params, timeout=60)
                else:
                    r = requests.post(url, data=params, timeout=60)
                data = r.json() if r.content else {}
            except (requests.RequestException, ValueError) as exc:
                last = InstagramError(f"Network problem talking to Instagram: {self._redact(exc)}")
                time.sleep(5 * 2 ** attempt)
                continue
            if r.ok and "error" not in data:
                return data
            err = data.get("error", {}) if isinstance(data, dict) else {}
            msg = self._redact(err.get("error_user_msg") or err.get("message") or r.text[:300])
            last = InstagramError(f"Instagram API error {err.get('code')}/{err.get('error_subcode')}: {msg}",
                                  err.get("code"), err.get("error_subcode"))
            if r.status_code >= 500 or err.get("is_transient") or err.get("code") in TRANSIENT_CODES:
                time.sleep(5 * 2 ** attempt)
                continue
            raise last
        raise last

    # ── account ───────────────────────────────────────────
    @property
    def user_id(self) -> str:
        if not self._user_id:
            if "instagram" not in self.host:
                raise InstagramError("Set IG_USER_ID (your Instagram professional account ID) when using graph.facebook.com.")
            me = self._call("GET", "me", fields="user_id,username")
            self._user_id = str(me.get("user_id") or me["id"])
        return self._user_id

    def account(self) -> dict:
        if "instagram" in self.host:
            return self._call("GET", "me", fields="user_id,username,account_type")
        return self._call("GET", self.user_id, fields="username")

    def publishing_limit(self) -> dict:
        return self._call("GET", f"{self.user_id}/content_publishing_limit", fields="quota_usage,config")

    def recent_media(self, limit: int = 15) -> list[dict]:
        return self._call("GET", f"{self.user_id}/media", fields="id,caption,permalink,timestamp",
                          limit=limit).get("data", [])

    # ── insights, comments and DMs ────────────────────────
    def followers(self) -> int:
        me = self._call("GET", self.user_id if "instagram" not in self.host else "me", fields="followers_count")
        return int(me.get("followers_count") or 0)

    def media_list(self, limit: int = 30) -> list[dict]:
        return self._call("GET", f"{self.user_id}/media", limit=limit,
                          fields="id,caption,permalink,timestamp,comments_count,media_product_type").get("data", [])

    def media_insights(self, media_id: str, metrics: list[str]) -> dict:
        """{metric: value}. Metrics Instagram doesn't offer for this post are dropped and asked again."""
        want = list(metrics)
        while want:
            try:
                data = self._call("GET", f"{media_id}/insights", metric=",".join(want)).get("data", [])
            except InstagramError as exc:
                bad = [m for m in want if m in str(exc)]
                if exc.code != 100 or len(want) == 1:
                    raise
                want = [m for m in want if m not in bad] if bad else want[:-1]
                continue
            out = {}
            for row in data:
                vals = row.get("values") or [{}]
                v = row.get("total_value", {}).get("value", vals[0].get("value"))
                if isinstance(v, (int, float)):
                    out[row["name"]] = v
            return out
        return {}

    def comments(self, media_id: str) -> list[dict]:
        return self._call("GET", f"{media_id}/comments", limit=50,
                          fields="id,text,username,timestamp,replies{username}").get("data", [])

    def private_reply(self, comment_id: str, text: str) -> dict:
        """One DM to the person who wrote the comment (allowed once per comment, within 7 days)."""
        return self._call("POST", f"{self.user_id}/messages", recipient=json.dumps({"comment_id": comment_id}),
                          message=json.dumps({"text": text}))

    def reply_to_comment(self, comment_id: str, text: str) -> dict:
        return self._call("POST", f"{comment_id}/replies", message=text)

    def find_by_ref(self, ref: str) -> dict | None:
        for m in self.recent_media():
            if ref in (m.get("caption") or ""):
                return m
        return None

    # ── publishing ────────────────────────────────────────
    def image_container(self, image_url: str, alt_text: str = "") -> str:
        params = {"image_url": image_url, "is_carousel_item": "true"}
        if alt_text and self._alt_text_ok:
            try:
                return self._call("POST", f"{self.user_id}/media", alt_text=alt_text, **params)["id"]
            except InstagramError as exc:
                if exc.code != 100:          # 100 = invalid parameter; retry without alt text
                    raise
                self._alt_text_ok = False
        return self._call("POST", f"{self.user_id}/media", **params)["id"]

    def carousel_container(self, children: list[str], caption: str, collaborators: list[str] | None = None) -> str:
        params = {"media_type": "CAROUSEL", "children": ",".join(children), "caption": caption}
        if collaborators:                      # a collab post: each account gets an invite to accept
            try:
                return self._call("POST", f"{self.user_id}/media", collaborators=json.dumps(collaborators), **params)["id"]
            except InstagramError as exc:
                if exc.code != 100:
                    raise
                print(f"  ! Instagram refused the collaborators ({exc}); posting without them")
        return self._call("POST", f"{self.user_id}/media", **params)["id"]

    def wait_until_ready(self, container_id: str, timeout: int = 240, every: int = 5) -> None:
        start = time.time()
        while True:
            status = self._call("GET", container_id, fields="status_code,status")
            code = status.get("status_code")
            if code in ("FINISHED", "PUBLISHED"):
                return
            if code in ("ERROR", "EXPIRED"):
                raise InstagramError(f"Instagram could not process media {container_id}: {status.get('status')}")
            if time.time() - start > timeout:
                raise InstagramError(f"Media {container_id} still not ready after {timeout}s (status {code})")
            time.sleep(every)

    def publish(self, creation_id: str) -> str:
        return self._call("POST", f"{self.user_id}/media_publish", creation_id=creation_id)["id"]

    def permalink(self, media_id: str) -> str:
        return self._call("GET", media_id, fields="permalink").get("permalink", "")

    def post_carousel(self, image_urls: list[str], caption: str, alt_texts: list[str],
                      collaborators: list[str] | None = None) -> dict:
        children = []
        for url, alt in zip(image_urls, alt_texts):
            children.append(self.image_container(url, alt))
        for cid in children:
            self.wait_until_ready(cid)
        carousel = self.carousel_container(children, caption, collaborators)
        self.wait_until_ready(carousel)
        media_id = self.publish(carousel)
        return {"media_id": media_id, "permalink": self.permalink(media_id)}

    def reel_container(self, video_url: str, caption: str, share_to_feed: bool = True,
                       trial: str | None = None, audio_name: str = "", thumb_offset: int | None = None,
                       cover_url: str = "") -> str:
        """A REELS container. `trial` (MANUAL or SS_PERFORMANCE) makes it a Trial Reel, shown first
        only to people who don't follow you. Optional extras are dropped if Instagram rejects them."""
        params = {"media_type": "REELS", "video_url": video_url, "caption": caption}
        extras = {}
        if trial:
            params["trial_params"] = json.dumps({"graduation_strategy": trial})
        else:
            params["share_to_feed"] = "true" if share_to_feed else "false"
        if audio_name:
            extras["audio_name"] = audio_name[:100]
        if thumb_offset:
            extras["thumb_offset"] = str(int(thumb_offset))    # cover frame, in milliseconds
        if cover_url:
            extras["cover_url"] = cover_url                     # a designed cover image (JPEG)
        try:
            return self._call("POST", f"{self.user_id}/media", **params, **extras)["id"]
        except InstagramError as exc:
            if exc.code != 100 or not extras:     # 100 = invalid parameter; try once without the extras
                raise
        return self._call("POST", f"{self.user_id}/media", **params)["id"]

    def post_reel(self, video_urls: list[str], caption: str, **options) -> dict:
        """Posts a reel. Instagram downloads the video itself; each URL is tried until one is
        processed. Video processing takes a minute or two."""
        if not video_urls:
            raise InstagramError("No public address for the reel video")
        problems = []
        for url in video_urls:
            try:
                container = self.reel_container(url, caption, **options)
                self.wait_until_ready(container, timeout=600, every=10)
            except InstagramError as exc:
                problems.append(f"{url.split('/')[2]}: {exc}")
                continue
            media_id = self.publish(container)
            return {"media_id": media_id, "permalink": self.permalink(media_id), "video_url": url}
        raise InstagramError("Instagram could not take the reel video. " + " | ".join(problems))

    def post_story(self, url: str, video: bool = False) -> dict:
        """Posts one image (JPEG) or video to your Story. Stories can't carry stickers through the API."""
        params = {"media_type": "STORIES", ("video_url" if video else "image_url"): url}
        container = self._call("POST", f"{self.user_id}/media", **params)["id"]
        self.wait_until_ready(container, timeout=600 if video else 240, every=10 if video else 5)
        return {"media_id": self.publish(container)}

    # ── token ─────────────────────────────────────────────
    def refresh_token(self) -> dict:
        """Instagram Login tokens last 60 days; this extends one that is at least a day old."""
        try:
            r = requests.get("https://graph.instagram.com/refresh_access_token",
                             params={"grant_type": "ig_refresh_token", "access_token": self.token}, timeout=60)
            data = r.json()
        except (requests.RequestException, ValueError) as exc:
            raise InstagramError(f"Token refresh failed: {self._redact(exc)}") from None
        if not r.ok or "access_token" not in data:
            raise InstagramError(f"Token refresh failed: {self._redact(data.get('error', data))}")
        return data
