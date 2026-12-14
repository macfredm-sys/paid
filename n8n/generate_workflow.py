"""Generates the n8n workflow JSON for the Shorts content agent.
Usage: python3 generate_workflow.py shorts-content-agent.json
"""
import json, sys, uuid

OUT = sys.argv[1]

def nid():
    return str(uuid.uuid4())

nodes = []
def node(name, ntype, version, pos, params, **extra):
    n = {"parameters": params, "id": nid(), "name": name, "type": ntype,
         "typeVersion": version, "position": pos}
    n.update(extra)
    nodes.append(n)
    return n

def assign(name, value, typ="string"):
    return {"id": nid(), "name": name, "value": value, "type": typ}

# ---------------------------------------------------------------- triggers
node("Every 2 Hours", "n8n-nodes-base.scheduleTrigger", 1.2, [0, 200],
     {"rule": {"interval": [{"field": "hours", "hoursInterval": 2}]}})

node("Paste a Video Link", "n8n-nodes-base.formTrigger", 2.2, [0, 420], {
    "formTitle": "Shorts Agent: process a video",
    "formDescription": "Paste any YouTube link. The AI agent writes hooks, clip ideas and post text, adds them to your Content Queue sheet and emails you.",
    "formFields": {"values": [
        {"fieldLabel": "Video URL", "placeholder": "https://www.youtube.com/watch?v=...", "requiredField": True},
        {"fieldLabel": "Notes for the agent", "fieldType": "textarea", "placeholder": "Optional: angle, timestamps, who is in it..."},
    ]},
    "options": {},
}, webhookId=nid())

# ---------------------------------------------------------------- config
CHANNELS = """UC6VcWc1rAoWdBCM0JxrRQ3A # Rockstar Games
UCWsDFcIhY2DBi3GB5uykGXA # IShowSpeed
UCvCfpQXRXdJdL07pzTIA6Cw # Kai Cenat Live
UCoEmptob-eEGKk18c2VplJg # Kai Cenat
UCmDTrq0LNgPodDOFZiSbsww # xQc
UCjiXtODGCCulmhwypZAWSag # Jynxzi
UC63anZxfVGHUEmfBAf5w7pw # CaseOh
UCh2aTKSbIyxpnOsbHsmV-ig # Agent 00"""

node("Config", "n8n-nodes-base.set", 3.4, [240, 300], {
    "assignments": {"assignments": [
        assign("channelIds", CHANNELS),
        assign("keywords", "GTA 6, GTA VI, GTA6, Grand Theft Auto VI, Vice City, Leonida"),
        assign("niche", "GTA 6 gaming Shorts (reactions, gameplay, streamer moments)"),
        assign("lookbackHours", 24, "number"),
        assign("maxVideosPerRun", 8, "number"),
        assign("includeShorts", False, "boolean"),
        assign("searchDescriptions", False, "boolean"),
        assign("notifyEmail", "you@example.com"),
    ]},
    "includeOtherFields": True,
    "options": {},
}, notesInFlow=True, notes="Edit your channels, keywords and email here")

node("Manual or Scheduled?", "n8n-nodes-base.if", 2.2, [460, 300], {
    "conditions": {
        "options": {"caseSensitive": True, "leftValue": "", "typeValidation": "loose", "version": 2},
        "conditions": [{
            "id": nid(),
            "leftValue": "={{ $json['Video URL'] }}",
            "rightValue": "",
            "operator": {"type": "string", "operation": "notEmpty", "singleValue": True},
        }],
        "combinator": "and",
    },
    "looseTypeValidation": True,
    "options": {},
})

# ---------------------------------------------------------------- scheduled branch
BUILD_FEEDS = r"""// One item per YouTube channel listed in Config.channelIds
const cfg = $('Config').first().json;
const ids = String(cfg.channelIds || '')
  .split('\n')
  .map(line => line.split('#')[0].trim())
  .filter(id => /^UC[\w-]{22}$/.test(id));

return ids.map(id => ({
  json: { channelId: id, feedUrl: `https://www.youtube.com/feeds/videos.xml?channel_id=${id}` },
}));"""

node("Build Feed URLs", "n8n-nodes-base.code", 2, [700, 200], {"jsCode": BUILD_FEEDS})

node("Fetch Channel Feed", "n8n-nodes-base.httpRequest", 4.2, [920, 200], {
    "url": "={{ $json.feedUrl }}",
    "options": {
        "response": {"response": {"responseFormat": "text", "outputPropertyName": "xml"}},
        "timeout": 20000,
    },
}, onError="continueRegularOutput", retryOnFail=True, maxTries=3)

PARSE = r"""// Parse the YouTube RSS feeds, keep fresh videos that match your keywords,
// rank them by views and cap how many go to the AI (controls cost).
const cfg = $('Config').first().json;
const lookbackMs = Number(cfg.lookbackHours || 24) * 3600 * 1000;
const maxVideos = Number(cfg.maxVideosPerRun || 8);
const includeShorts = cfg.includeShorts === true || cfg.includeShorts === 'true';
// Off by default: many channels put "GTA 6" in every description's boilerplate
const searchDescriptions = cfg.searchDescriptions === true || cfg.searchDescriptions === 'true';
const keywords = String(cfg.keywords || '')
  .split(',').map(k => k.trim().toLowerCase()).filter(Boolean);

const decode = s => String(s || '')
  .replace(/<!\[CDATA\[([\s\S]*?)\]\]>/g, '$1')
  .replace(/&amp;/g, '&').replace(/&lt;/g, '<').replace(/&gt;/g, '>')
  .replace(/&quot;/g, '"').replace(/&#39;/g, "'").trim();
const tag = (block, name) => {
  const m = block.match(new RegExp(`<${name}[^>]*>([\\s\\S]*?)</${name}>`));
  return m ? decode(m[1]) : '';
};
const attr = (block, name, a) => {
  const m = block.match(new RegExp(`<${name}[^>]*\\s${a}="([^"]*)"`));
  return m ? decode(m[1]) : '';
};

const now = Date.now();
const videos = [];
for (const item of $input.all()) {
  const xml = item.json.xml;
  if (typeof xml !== 'string' || !xml.includes('<feed')) continue; // feed failed: skip
  const channel = tag(xml.split('<entry>')[0], 'title');
  for (const entry of xml.split('<entry>').slice(1)) {
    const videoId = tag(entry, 'yt:videoId');
    const title = tag(entry, 'title');
    const description = tag(entry, 'media:description');
    const link = attr(entry, 'link', 'href');
    const published = tag(entry, 'published');
    const isShort = link.includes('/shorts/');
    const views = Number(attr(entry, 'media:statistics', 'views') || 0);

    if (!videoId || !published) continue;
    if (now - new Date(published).getTime() > lookbackMs) continue;
    if (isShort && !includeShorts) continue;
    const haystack = (searchDescriptions ? `${title} ${description}` : title).toLowerCase();
    if (keywords.length && !keywords.some(k => haystack.includes(k))) continue;

    videos.push({
      videoId, title, channel, isShort, views, published,
      url: `https://www.youtube.com/watch?v=${videoId}`,
      thumbnail: attr(entry, 'media:thumbnail', 'url'),
      description: description.slice(0, 1500),
      notes: '',
      source: 'scheduled',
    });
  }
}

videos.sort((a, b) => b.views - a.views);
return videos.slice(0, maxVideos).map(v => ({ json: v }));"""

node("Parse & Filter New Videos", "n8n-nodes-base.code", 2, [1140, 200], {"jsCode": PARSE})

node("Skip Already Processed", "n8n-nodes-base.removeDuplicates", 2, [1360, 200], {
    "operation": "removeItemsSeenInPreviousExecutions",
    "logic": "removeItemsWithAlreadySeenKeyValues",
    "dedupeValue": "={{ $json.videoId }}",
    "options": {"historySize": 10000},
})

# ---------------------------------------------------------------- manual branch
node("Get Video Info", "n8n-nodes-base.httpRequest", 4.2, [700, 420], {
    "url": "https://www.youtube.com/oembed",
    "sendQuery": True,
    "queryParameters": {"parameters": [
        {"name": "url", "value": "={{ $json['Video URL'] }}"},
        {"name": "format", "value": "json"},
    ]},
    "options": {"timeout": 20000},
}, onError="continueRegularOutput")

VID_EXPR = ("={{ (($('Manual or Scheduled?').item.json['Video URL'] || '')"
            ".match(/(?:v=|youtu\\.be\\/|shorts\\/|live\\/)([\\w-]{11})/) || [])[1] || '' }}")
node("Normalize Manual Video", "n8n-nodes-base.set", 3.4, [920, 420], {
    "assignments": {"assignments": [
        assign("videoId", VID_EXPR),
        assign("title", "={{ $json.title || 'Unknown title' }}"),
        assign("channel", "={{ $json.author_name || 'Unknown channel' }}"),
        assign("url", "={{ $('Manual or Scheduled?').item.json['Video URL'] }}"),
        assign("thumbnail", "={{ $json.thumbnail_url || '' }}"),
        assign("isShort", "={{ $('Manual or Scheduled?').item.json['Video URL'].includes('/shorts/') }}", "boolean"),
        assign("views", 0, "number"),
        assign("published", "={{ $now.toISO() }}"),
        assign("description", ""),
        assign("notes", "={{ $('Manual or Scheduled?').item.json['Notes for the agent'] || '' }}"),
        assign("source", "manual"),
    ]},
    "options": {},
})

# ---------------------------------------------------------------- AI agent
node("Video Queue", "n8n-nodes-base.noOp", 1, [1580, 300], {})

SYSTEM = """You are a Shorts content strategist for a creator in this niche: {{ $('Config').first().json.niche }}.
For each YouTube video you receive, decide whether it is worth clipping into vertical Shorts and write ready-to-post copy.

Rules:
- Hooks: 6 words max, ALL CAPS, creator's name first, then the moment (e.g. "SPEED FOUND KFC IN GTA 6"). Only promise what the video could actually show.
- Titles: up to 70 characters, starting with the creator's name.
- Clip ideas: concrete moments a stranger would stop scrolling for. Each needs a premise (something nameable) and a payoff the viewer sees. No interviews, menus, backstory or opinions.
- No spoilers: never pitch story endings, full cutscenes or leaked footage.
- Always credit the creator or channel by their real name.
- Hashtags: 3 to 5, lowercase, always relevant.
- Priority: high = big creator or big views and a clear clippable moment; low = talky, off-niche or already a Short.
- If the video is not worth clipping, set worth_clipping to false and explain why in one sentence; still fill the other fields briefly.
- Write in English. Return only the structured output."""

PROMPT = """=Video to analyse:
Title: {{ $json.title }}
Channel: {{ $json.channel }}
URL: {{ $json.url }}
Published: {{ $json.published }}
Views so far: {{ $json.views }}
Is already a Short: {{ $json.isShort }}
Description:
{{ $json.description || '(none)' }}

Creator notes: {{ $json.notes || '(none)' }}"""

node("Shorts Content Agent", "@n8n/n8n-nodes-langchain.agent", 2, [1800, 300], {
    "promptType": "define",
    "text": PROMPT,
    "hasOutputParser": True,
    "options": {"systemMessage": "=" + SYSTEM, "maxIterations": 5},
}, retryOnFail=True, maxTries=2, waitBetweenTries=5000, onError="continueRegularOutput")

node("Claude", "@n8n/n8n-nodes-langchain.lmChatAnthropic", 1.6, [1720, 520], {
    "model": {"__rl": True, "mode": "id", "value": "claude-sonnet-5-5"},
    "options": {"maxTokensToSample": 2000, "temperature": 0.7},
})

SCHEMA = {
    "type": "object",
    "properties": {
        "worth_clipping": {"type": "boolean"},
        "priority": {"type": "string", "enum": ["high", "medium", "low"]},
        "why": {"type": "string", "description": "One sentence: why this priority"},
        "creator_credit": {"type": "string"},
        "hook_titles": {"type": "array", "items": {"type": "string"}, "minItems": 3, "maxItems": 3},
        "short_title": {"type": "string", "description": "Up to 70 characters, creator name first"},
        "clip_ideas": {"type": "array", "items": {"type": "object", "properties": {
            "moment": {"type": "string"}, "hook": {"type": "string"}},
            "required": ["moment", "hook"]}, "maxItems": 5},
        "caption": {"type": "string", "description": "On-screen caption / first line"},
        "youtube_shorts_post": {"type": "string"},
        "tiktok_post": {"type": "string"},
        "instagram_post": {"type": "string"},
        "hashtags": {"type": "array", "items": {"type": "string"}, "minItems": 3, "maxItems": 5},
    },
    "required": ["worth_clipping", "priority", "why", "creator_credit", "hook_titles", "short_title",
                 "clip_ideas", "caption", "youtube_shorts_post", "tiktok_post", "instagram_post", "hashtags"],
}
node("Structured Output", "@n8n/n8n-nodes-langchain.outputParserStructured", 1.2, [1960, 520], {
    "schemaType": "manual",
    "inputSchema": json.dumps(SCHEMA, indent=2),
})

# ---------------------------------------------------------------- output
node("Only Successful Results", "n8n-nodes-base.filter", 2.2, [2100, 300], {
    "conditions": {
        "options": {"caseSensitive": True, "leftValue": "", "typeValidation": "loose", "version": 2},
        "conditions": [{
            "id": nid(),
            "leftValue": "={{ $json.output }}",
            "rightValue": "",
            "operator": {"type": "object", "operation": "notEmpty", "singleValue": True},
        }],
        "combinator": "and",
    },
    "looseTypeValidation": True,
    "options": {},
})

V = "$('Video Queue').item.json"
O = "$json.output"
ROW = [
    ("Date Added", "={{ $now.toFormat('yyyy-MM-dd HH:mm') }}"),
    ("Status", "={{ " + O + ".worth_clipping ? 'To clip' : 'Skipped' }}"),
    ("Priority", "={{ " + O + ".priority }}"),
    ("Channel", "={{ " + V + ".channel }}"),
    ("Video Title", "={{ " + V + ".title }}"),
    ("Video URL", "={{ " + V + ".url }}"),
    ("Published", "={{ " + V + ".published }}"),
    ("Views", "={{ " + V + ".views }}"),
    ("Hook 1", "={{ " + O + ".hook_titles[0] || '' }}"),
    ("Hook 2", "={{ " + O + ".hook_titles[1] || '' }}"),
    ("Hook 3", "={{ " + O + ".hook_titles[2] || '' }}"),
    ("Short Title", "={{ " + O + ".short_title }}"),
    ("Clip Ideas", "={{ (" + O + ".clip_ideas || []).map((c, i) => `${i + 1}. ${c.hook}: ${c.moment}`).join('\\n') }}"),
    ("Caption", "={{ " + O + ".caption }}"),
    ("YouTube Shorts Post", "={{ " + O + ".youtube_shorts_post }}"),
    ("TikTok Post", "={{ " + O + ".tiktok_post }}"),
    ("Instagram Post", "={{ " + O + ".instagram_post }}"),
    ("Hashtags", "={{ (" + O + ".hashtags || []).join(' ') }}"),
    ("Credit", "={{ " + O + ".creator_credit }}"),
    ("Why", "={{ " + O + ".why }}"),
    ("Clipper Prompt", "={{ 'make Shorts from ' + " + V + ".url }}"),
    ("Source", "={{ " + V + ".source }}"),
]

node("Save to Content Queue", "n8n-nodes-base.googleSheets", 4.5, [2320, 300], {
    "operation": "append",
    "documentId": {"__rl": True, "mode": "url", "value": ""},
    "sheetName": {"__rl": True, "mode": "name", "value": "Content Queue"},
    "columns": {
        "mappingMode": "defineBelow",
        "value": {k: v for k, v in ROW},
        "matchingColumns": [],
        "schema": [{"id": k, "displayName": k, "required": False, "defaultMatch": False,
                    "display": True, "type": "string", "canBeUsedToMatch": True} for k, _ in ROW],
    },
    "options": {"cellFormat": "USER_ENTERED"},
}, notesInFlow=True, notes="Paste your Google Sheet URL in Document")

DIGEST = r"""// Build one HTML email for everything processed in this run
const rows = $input.all().map(i => i.json);
const esc = s => String(s ?? '').replace(/&/g, '&amp;').replace(/</g, '&lt;').replace(/>/g, '&gt;');
const order = { high: 0, medium: 1, low: 2 };
rows.sort((a, b) => (order[a.Priority] ?? 3) - (order[b.Priority] ?? 3));
const toClip = rows.filter(r => r.Status === 'To clip').length;

const cards = rows.map(r => `
  <div style="border:1px solid #ddd;border-radius:8px;padding:12px 16px;margin:0 0 12px">
    <div style="font-size:12px;color:#666">${esc(r.Priority).toUpperCase()} · ${esc(r.Status)} · ${esc(r.Channel)} · ${Number(r.Views || 0).toLocaleString()} views</div>
    <div style="font-size:16px;font-weight:600;margin:4px 0"><a href="${esc(r['Video URL'])}">${esc(r['Video Title'])}</a></div>
    <div><b>Hooks:</b> ${[r['Hook 1'], r['Hook 2'], r['Hook 3']].filter(Boolean).map(esc).join(' &nbsp;|&nbsp; ')}</div>
    <div style="white-space:pre-line;margin-top:6px"><b>Clip ideas:</b>\n${esc(r['Clip Ideas'])}</div>
    <div style="margin-top:6px"><b>Post:</b> ${esc(r['YouTube Shorts Post'])} ${esc(r.Hashtags)}</div>
    <div style="margin-top:6px;color:#666"><i>${esc(r.Why)}</i></div>
  </div>`).join('');

return [{ json: {
  subject: `Shorts Agent: ${toClip} to clip, ${rows.length} reviewed`,
  html: `<div style="font-family:Arial,sans-serif;max-width:680px">
    <h2 style="margin:0 0 12px">${toClip} new videos worth clipping</h2>${cards}
    <p style="color:#888;font-size:12px">Full copy is in your Content Queue sheet.</p></div>`,
} }];"""

node("Build Email Digest", "n8n-nodes-base.code", 2, [2540, 300], {"jsCode": DIGEST})

node("Email Me", "n8n-nodes-base.gmail", 2.1, [2760, 300], {
    "sendTo": "={{ $('Config').first().json.notifyEmail }}",
    "subject": "={{ $json.subject }}",
    "emailType": "html",
    "message": "={{ $json.html }}",
    "options": {"appendAttribution": False},
}, webhookId=nid())

# ---------------------------------------------------------------- sticky note
nodes.append({
    "parameters": {
        "content": "## Shorts Content Agent\n"
                   "**Every 2 hours** it checks your YouTube channels, keeps fresh videos matching your keywords, "
                   "skips ones it already did, and asks **Claude** for hooks, clip ideas and ready-to-paste post text. "
                   "Results go to Google Sheets and you get one email.\n\n"
                   "**Or** open the form (Paste a Video Link) to run it on any single video.\n\n"
                   "**Setup:** 1) Edit *Config*. 2) Add credentials on *Claude*, *Save to Content Queue*, *Email Me*. "
                   "3) Paste your sheet URL. 4) Activate.",
        "height": 300, "width": 460, "color": 4,
    },
    "id": nid(), "name": "Read Me", "type": "n8n-nodes-base.stickyNote", "typeVersion": 1,
    "position": [-40, -160],
})

# ---------------------------------------------------------------- connections
def main(*targets):
    return {"main": [[{"node": t, "type": "main", "index": 0} for t in targets]]}

connections = {
    "Every 2 Hours": main("Config"),
    "Paste a Video Link": main("Config"),
    "Config": main("Manual or Scheduled?"),
    "Manual or Scheduled?": {"main": [
        [{"node": "Get Video Info", "type": "main", "index": 0}],
        [{"node": "Build Feed URLs", "type": "main", "index": 0}],
    ]},
    "Build Feed URLs": main("Fetch Channel Feed"),
    "Fetch Channel Feed": main("Parse & Filter New Videos"),
    "Parse & Filter New Videos": main("Skip Already Processed"),
    "Skip Already Processed": main("Video Queue"),
    "Get Video Info": main("Normalize Manual Video"),
    "Normalize Manual Video": main("Video Queue"),
    "Video Queue": main("Shorts Content Agent"),
    "Claude": {"ai_languageModel": [[{"node": "Shorts Content Agent", "type": "ai_languageModel", "index": 0}]]},
    "Structured Output": {"ai_outputParser": [[{"node": "Shorts Content Agent", "type": "ai_outputParser", "index": 0}]]},
    "Shorts Content Agent": main("Only Successful Results"),
    "Only Successful Results": main("Save to Content Queue"),
    "Save to Content Queue": main("Build Email Digest"),
    "Build Email Digest": main("Email Me"),
}

workflow = {
    "name": "Shorts Content Agent (Claude)",
    "nodes": nodes,
    "connections": connections,
    "settings": {"executionOrder": "v1", "saveManualExecutions": True},
    "pinData": {},
    "active": False,
    "tags": [],
}

with open(OUT, "w") as f:
    json.dump(workflow, f, indent=2, ensure_ascii=False)
print("wrote", OUT, len(nodes), "nodes")
