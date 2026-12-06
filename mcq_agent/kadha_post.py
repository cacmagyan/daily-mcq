"""Posts a finished Decode കഥ reel (stories/<name>/out/<part>.mp4) on Decode CA CMA, with the caption in
stories/<name>/<part>.caption.txt. Records the post in stories/<name>/posted.json; never posts twice
(the caption's last line is "ref ...", looked for among recent posts first)."""

from __future__ import annotations

import json
import os
import re
import sys

from .config import ROOT, Config


def post(name: str, part: str) -> int:
    from .hosting import video_urls
    from .instagram import Instagram

    cfg = Config()
    base = ROOT / "stories" / name
    caption = (base / f"{part}.caption.txt").read_text().strip()
    rec = base / "posted.json"
    posted = json.loads(rec.read_text()) if rec.exists() else {}
    if part in posted:
        print(f"already posted: {posted[part].get('permalink')}")
        return 0
    ml = cfg.raw.get("malayalam") or {}
    token = "".join(os.environ.get("IG_ACCESS_TOKEN_DECODE", "").split())
    if not token:
        print("IG_ACCESS_TOKEN_DECODE is missing")
        return 1
    ig = Instagram(host=cfg.instagram.get("graph_host", "graph.instagram.com"),
                   version=cfg.instagram.get("api_version", "v26.0"), token=token, user_id=str(ml.get("ig_user_id", "")))
    ref = re.search(r"ref (\S+)\s*$", caption).group(1)
    already = ig.find_by_ref(ref)
    if already:
        result = {"media_id": already["id"], "permalink": already.get("permalink", ""), "note": "found existing post"}
    else:
        result = ig.post_reel(video_urls(base / "out" / f"{part}.mp4", cfg.instagram), caption, share_to_feed=True,
                              trial=None, audio_name="Decode കഥകൾ · Original audio", thumb_offset=6000)
    result["posted_at"] = cfg.now().isoformat(timespec="seconds")
    posted[part] = result
    rec.write_text(json.dumps(posted, indent=1, ensure_ascii=False))
    print(f"posted: {result.get('permalink')}")
    return 0


if __name__ == "__main__":
    sys.exit(post(sys.argv[1], sys.argv[2]))
