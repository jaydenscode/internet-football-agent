# Internet Football posting agent

Posts 3–5 times a day to your Facebook Page, by itself:

1. **Finds what's hot.** Pulls the last ~30 hours of NFL + college football headlines (Google News, ESPN, CBS)
   and ranks stories by how many outlets are covering them at once.
2. **Decides what to post.** Claude picks a viral or semi-viral story and checks the facts with web search.
   If nothing is hot enough (or it was already covered), it makes an evergreen post instead:
   who-you-taking QB debates, build-your-lineup, hot takes, nostalgia.
3. **Makes it.** Writes the caption in your voice ([voice.md](voice.md)) and renders a branded graphic with
   player photos (5 templates: headline, this-or-that, hot take, lineup, big stat), or makes a text-only post.
4. **Posts it** through the official Facebook Graph API.

**Schedule:** each day it picks 3–5 random times inside engagement windows (morning, lunch, after work,
prime time, late night). It always includes prime time, never posts more than 5 times, and leaves at least 75 minutes between posts.

It runs on **GitHub Actions**, so it keeps going while your laptop is off.

---

## Setup (about 20 minutes, one time)

### 1. Claude API key
[console.anthropic.com](https://console.anthropic.com) → API Keys → Create key. Add a few dollars of credit.
Rough cost: about $0.15–0.30 per post, so roughly $15–35 a month at 3–5 posts a day.

### 2. Facebook Page token
1. [developers.facebook.com](https://developers.facebook.com) → **Create App** with the "Manage everything on your Page" use case.
   In the app's use case settings, add `pages_manage_posts` and `pages_read_engagement`.
2. **Tools → Graph API Explorer**: pick the app and add the permissions `pages_show_list`, `pages_read_engagement`,
   `pages_manage_posts` and `business_management`. The last one is needed because the Internet Football page is owned by a business portfolio.
   Click **Generate Access Token**, and in the pop-up pick the Internet Football business and page.
3. Click the ⓘ next to the token → **Open in Access Token Tool** → **Extend Access Token**, then copy the long-lived token.
4. Put it on an `FB_USER_TOKEN=` line in `.env` and run `.venv/bin/python run.py setup-facebook`. That swaps it for a
   Page token that never expires, fills in `FB_PAGE_ID` / `FB_PAGE_ACCESS_TOKEN`, and removes the temporary token.
   Then `run.py check` confirms it.

Treat the Page token like a password.

### 3. Put it on GitHub (runs in the cloud)
1. Create a **private** repo on GitHub and push this folder to it. `.env` is git-ignored, so your keys stay off GitHub.
2. Repo → **Settings → Secrets and variables → Actions**:
   - **Secrets:** `ANTHROPIC_API_KEY`, `FB_PAGE_ID`, `FB_PAGE_ACCESS_TOKEN`
   - **Variables:** `DRY_RUN` = `true` (for now), `PAGE_NAME`, `PAGE_HANDLE` (`@internetfootball_`), `TIMEZONE` (e.g. `America/Chicago`),
     and optionally `BRAND_PRIMARY` / `BRAND_SECONDARY` / `BRAND_BG` (hex colors for the graphics).
3. **Actions** tab → "Football page agent" → **Run workflow** → choose `check` to confirm the Facebook token works.
4. Run it with `now` a few times. In dry-run mode nothing is posted. Open each run and download the
   **post-…** artifact to see the graphic and caption it would have posted.
5. When you like what you see, change the `DRY_RUN` variable to `false`. Done: it now posts on its own schedule.

**How it stays running:** GitHub's built-in timer turned out to skip most runs, so the agent runs itself instead.
A "loop" run stays on for about 5.5 hours, checks every 10 minutes whether a post is due, and starts the next loop run
just before it ends. An hourly GitHub timer is kept only as a safety net that restarts the loop if it ever stops.
The repo is public so these runs are free (public repos get unlimited Actions minutes). Keys stay in GitHub secrets
and never appear in the code or logs.

**To pause posting:** set the `DRY_RUN` variable to `true` (it keeps running but posts nothing). **To stop it completely:**
Actions → "Football page agent" → **⋯ → Disable workflow**, then cancel the running "loop" run.

---

## Running it on your laptop (optional, for testing)

```bash
cd "Facebook Agent"
python3 -m venv .venv && .venv/bin/pip install -r requirements.txt
cp .env.example .env          # then fill in .env
.venv/bin/python run.py trends            # what's trending right now
.venv/bin/python run.py now               # make one post (saved to output/ while DRY_RUN=true)
.venv/bin/python run.py now --evergreen   # force a debate/lineup post
.venv/bin/python run.py plan              # today's posting times
.venv/bin/python run.py samples           # preview all 5 graphic templates
```

## Customizing
- **Voice, tone, what to post or never post:** edit [voice.md](voice.md). It's plain English.
- **Colors and page name on graphics:** the `BRAND_*` / `PAGE_*` settings.
- **Posting windows:** `WINDOWS` in [agent/scheduler.py](agent/scheduler.py).
- **Your own fonts:** drop `Anton-Regular.ttf` / `ArchivoBlack-Regular.ttf` (or any .ttf renamed to those) into `assets/fonts/`.
- **Everything it posted:** `data/history.json`.

## Photos
For posts about specific players, coaches or teams, Claude picks what to search for (e.g. "Vince Young Texas Longhorns").
The agent runs a Bing image search, skips watermarked stock sites and junk results, and has Claude look at the top
results and pick the cleanest photo of the right subject, along with where they are in the frame so the crop keeps them in view.
The photo URLs used for each post are saved in `data/history.json`.

Most sports photos online are owned by photo agencies, the media or the teams, so using them can bring copyright claims
against the page. You've chosen to handle that yourself.
