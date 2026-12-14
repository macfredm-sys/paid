# Shorts Content Agent (n8n + Claude)

An n8n workflow that handles the repetitive part of running a Shorts channel:

1. **Every 2 hours** it checks your YouTube channels by RSS. It needs no YouTube API key.
2. It keeps only **fresh** videos (last 24 h by default) whose titles match your keywords. It drops Shorts and ranks videos by views.
3. It **skips videos it has already processed**.
4. A **Claude AI agent** reads each video and writes:
   - whether it is worth clipping, its priority and why
   - 3 hook titles (6 words max, in caps, starting with the creator's name)
   - up to 5 clip ideas
   - a caption and ready-to-paste posts for YouTube Shorts, TikTok and Instagram
   - 3 to 5 hashtags and the creator credit
5. Each result is added as a row to your **Content Queue** Google Sheet.
6. You get **one email digest** per run, with high-priority videos first.

There is also a **form** ("Paste a Video Link") to run the agent on any single YouTube link whenever you want.

Each row also has a **Clipper Prompt** (`make Shorts from <url>`). Paste it into Claude Code in this repo, and the `gta6-clipper` skill renders the actual 9:16 Shorts on your PC.

```
Every 2 Hours ─┐                    ┌─ Get Video Info ─ Normalize ─────────────────┐
               ├─ Config ─ Manual? ─┤                                              ├─ Video Queue ─ Shorts Content Agent ─ Save to Sheet ─ Email Digest
Paste a Link ──┘                    └─ Build Feeds ─ Fetch RSS ─ Parse & Filter ─ Skip Done ┘        (Claude + Structured Output)
```

## Setup (about 10 minutes)

### 1. Import
In n8n, go to **Workflows → Create → ⋯ → Import from File** and pick `shorts-content-agent.json`.
Tested on n8n **2.50.9**. Use n8n 2.x: n8n Cloud, or self-hosted with Docker or `npx n8n` (which needs Node 24).

### 2. Create the sheet
Create a Google Sheet with a tab named **`Content Queue`**. Paste the header row from
`content-queue-headers.csv` into row 1.

### 3. Add credentials. Three nodes need them:
| Node | Credential | Where to get it |
|---|---|---|
| **Claude** | Anthropic API | console.anthropic.com → API Keys |
| **Save to Content Queue** | Google Sheets OAuth2 | Sign in with Google from n8n. Then paste your sheet URL into **Document**. |
| **Email Me** | Gmail OAuth2 | Sign in with Google from n8n |

### 4. Edit **Config**
| Field | What it does |
|---|---|
| `channelIds` | One YouTube channel ID per line (`UC…`). Text after `#` is a note. It is prefilled with the channels from the clipper's `channels.txt`. |
| `keywords` | Comma-separated. A video is kept if its title contains any of them. Leave it empty to keep every video. |
| `searchDescriptions` | Also match keywords in descriptions. It is off by default, because many channels put "GTA 6" in every description. |
| `niche` | Tells the agent what your channel is about |
| `lookbackHours` | How old a video can be and still count as new |
| `maxVideosPerRun` | Limits how many videos go to Claude per run, which controls cost |
| `includeShorts` | Also process videos that are already Shorts |
| `notifyEmail` | Where the digest is sent. **Change this from `you@example.com`.** |

### 5. Test, then activate
- Click **Test workflow**. It runs the scheduled path, because the schedule trigger is selected.
- Open **Paste a Video Link → Test step** to try the form with one link.
- Turn the workflow **Active** and it runs every 2 hours on its own.

## Changing things
- **Change the AI's style or rules:** edit the *System Message* in **Shorts Content Agent**.
- **Use a different model:** open **Claude** and set the model ID. The default is `claude-sonnet-5-5`. `claude-haiku-5-5` is cheaper, and `claude-opus-5-5` gives the best quality.
- **Run more or less often:** edit **Every 2 Hours**.
- **Use another niche:** change `channelIds`, `keywords` and `niche`. Nothing else is tied to GTA.
- **Get Slack or Telegram messages instead of email:** replace **Email Me** with a Slack or Telegram node and use `{{ $json.subject }}`.

## Regenerating the JSON
`generate_workflow.py` builds `shorts-content-agent.json`:
`python3 generate_workflow.py shorts-content-agent.json`.
Editing inside n8n and re-exporting also works.

## Cost
Each video is one Claude call of about 1–2k tokens. With `maxVideosPerRun = 8` and 12 runs a day, the worst case is about 100 calls a day. In practice it makes far fewer, because only new videos that match your keywords reach the agent.

## Troubleshooting
- **Nothing is processed:** there are no new videos that match your keywords within `lookbackHours`. To test, raise `lookbackHours` to `720`.
  "Skip Already Processed" remembers videos across runs. To reset it, open that node and use *Clear deduplication history*.
- **A feed fails:** that channel is skipped and the other channels still run. Check the channel ID; it must start with `UC` and be 24 characters long.
- **The agent errors on one video:** that video is dropped from the sheet and the email, and the rest go through.
