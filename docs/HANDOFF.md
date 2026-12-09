# Handoff: everything a new chat needs (CACMA Gyan / Decode CA CMA agent)

Start a new chat with: "Read docs/HANDOFF.md in cacmagyan/daily-mcq and continue as my Instagram agent."

## Standing rules (from the owner)
- Never paste tokens or keys in chat. Secrets live only in GitHub Secrets. The repo is public: no tokens in logs.
- Claude never types API keys, passwords or IDs into fields, and never accepts terms on the owner's behalf.
- Malayalam (Decode CA CMA) posts go out automatically, no approval needed.
- Story videos and anything new: send to the owner first, post only after "post".
- Don't use the owner's name (Rahul) in stories.

## Accounts
- @cacmagyan (English) and @decodecacma "Decode CA CMA" (Malayalam). Secrets: IG_ACCESS_TOKEN, IG_ACCESS_TOKEN_DECODE,
  GEMINI_API_KEY (free tier: 10 voice requests/day, resets 13:30 IST), CLOUDINARY_URL, Claude token.
- Google Flow (3D AI clips): two Google accounts are signed in to the desktop app's browser (the second one via ?authuser=<its email>).
  Omni 1.2 Flash, 720p, 9:16, 8 s = 24 credits. Both accounts nearly empty on 7 Dec.
- Gemini app (images, character sheets) on the first Google account. Higgsfield connector: Epidemic Sound effects
  (download links last 24 h; GitHub Actions can fetch them, the Claude container can't).

## How the repo works (GitHub Actions)
- prepare.yml (evening): next day's MCQs, concept notes, explainers. Input explainer_only=true remakes missing,
  failed or held explainers (a kept script is reused; delete the json to get a new script).
- extras.yml: trap/PYQ reels, Malayalam explainers. Inputs: date, ml_explainer=1 (evening) or 2 (morning).
- publish.yml: posts what is due ("two per run"). Inputs dry_run=false, only=<kind>. GitHub often skips scheduled
  runs: if a post is missing, dispatch publish.yml by hand (`gh api -X POST .../dispatches`).
- kadha.yml: story videos. Inputs name, part, sfx (JSON name->link). kadha-post.yml posts a story (name, part).
- Trap reels: Tue and Sat = tax; Mon = QT. Explainers 08:30/09:00 (slot 2) and 19:30/20:00 (slot "").
- Law focus for concepts: 5-18 Dec (config.yaml concepts.law_focus).

## Explainer quality (fixed 7 Dec)
- Story scripts: one everyday example, one deciding question, at most 3 points, plain words, ends with a simple
  test (yes/no only for two-way comparisons). A "first-year student" clarity check rewrites anything below 8/10.
  The fact checker only flags what is false, never asks for more detail. Malayalam = spoken tea-shop Malayalam.
- To remake a posted Malayalam explainer: rewrite queue/<date>/explainer[2].json script lines by hand, run
  extras ml_explainer, change the caption's "ref ..." to a new ref (…b), rename the old posted.json entry to *_v1,
  then publish only=explainer[2]_ml. The owner deletes the old post (the API can't delete).

## Stories ("Decode കഥ")
- stories/arjun: "അർജുന്റെ CA യാത്ര". 2D version posted (DgnXwKeyUEG); 3D Flow version posted 7 Dec (DgpUW2egR-H).
- 3D cut: stories/arjun/cut3d.json + clips/c1-c8.mp4, rendered by mcq_agent/kadha_cut.py. Slots already wait for
  c5n (night marksheet), c6n (Achan speaking, lip-sync), c2b (phone close-up), c9 (exam hall); missing clips fall
  back. Known flaw: in c5/c6 Achan wears two pairs of glasses. Prompt rule: "only ONE pair of glasses, pushed up".
- Voices cached in stories/<name>/voices (Gemini takes are reused, no new requests).
- Owner likes: calm narrator storytelling (like kadha_lokham_23), 3D Pixar look, ~1.5-2 min, real sound effects.

## Open items
- Meta App Review (reply bot, comment NOTES -> DM) submitted 6 Dec, "in review" (up to 20 days). Check at
  the Meta developer dashboard (App Review → Submissions) in the desktop app's browser. When approved:
  ask the owner before switching to Live, then enable the reply bot on both channels.
- Suggested to the owner: a paid Gemini key (stops missed Malayalam morning posts when the free quota runs out).
- When Flow credits return: remake c5n + c6n (48 credits) and make the next story with the same workflow.
