import os
import json
import base64
import datetime
import urllib.request

GH_PAT = os.environ.get("GH_PAT", "").strip()
TG_BOT_TOKEN = os.environ.get("TG_BOT_TOKEN", "").strip()
TG_CHAT_ID = os.environ.get("TG_CHAT_ID", "").strip()
TG_CHANNEL_ID = os.environ.get("TG_CHANNEL_ID", "").strip()

SLASH = chr(47)
COLON = chr(58)
DOT = chr(46)

def make_url(*parts):
    return "https" + COLON + SLASH + SLASH + SLASH.join(parts)

GH_API = make_url("api" + DOT + "github" + DOT + "com")
TG_API = make_url("api" + DOT + "telegram" + DOT + "org", "bot" + TG_BOT_TOKEN)
OWNER = "karanking222-prog"

REPOS = [
    ("Pothigai Edit (India)", "women-lifestyle-hq"),
    ("Euro & UK Smart Desk", "euro-uk-hq"),
    ("Smart Desk Tools Factory", "smart-tools-vault")
]

def gh_get(path):
    url = GH_API + SLASH + path.lstrip(SLASH)
    req = urllib.request.Request(url, headers={
        "Authorization": f"Bearer {GH_PAT}",
        "Accept": "application/vnd.github+json",
        "User-Agent": "JarvisCommandAgent"
    })
    with urllib.request.urlopen(req, timeout=20) as r:
        return json.loads(r.read().decode())

def get_repo_status(repo):
    try:
        runs = gh_get(f"repos/{OWNER}/{repo}/actions/runs?per_page=1").get("workflow_runs", [])
        if not runs:
            return "NO RUNS", "Never triggered"
        latest = runs[0]
        status = latest.get("status", "")
        conclusion = latest.get("conclusion") or status
        created = latest.get("created_at", "")[:16].replace("T", " ")
        icon = "GREEN" if conclusion == "success" else ("RUNNING" if status == "in_progress" else f"ALERT ({conclusion})")
        return icon, created + " UTC"
    except Exception as e:
        return "ERROR", str(e)[:40]

def get_repo_counts(repo):
    total = 0
    pending_state = "None"
    try:
        hist_file = gh_get(f"repos/{OWNER}/{repo}/contents/history.json")
        raw = base64.b64decode(hist_file["content"]).decode("utf-8")
        data = json.loads(raw)
        if isinstance(data, list):
            total = len(data)
        elif isinstance(data, dict):
            total = len(data.get("tools", []))
    except Exception:
        total = 0

    try:
        pend_file = gh_get(f"repos/{OWNER}/{repo}/contents/pending_post.json")
        raw_p = base64.b64decode(pend_file["content"]).decode("utf-8")
        pdata = json.loads(raw_p)
        st = pdata.get("status", "unknown")
        title = pdata.get("title", "")[:38]
        if st == "pending":
            pending_state = f"WAITING YES ({title})"
        else:
            pending_state = f"Published ({title})"
    except Exception:
        pending_state = "Idle"
    return total, pending_state

def get_tg_subscribers():
    if not TG_BOT_TOKEN or not TG_CHANNEL_ID:
        return "N/A"
    try:
        url = f"{TG_API}/getChatMemberCount?chat_id={TG_CHANNEL_ID}"
        res = json.loads(urllib.request.urlopen(url, timeout=15).read().decode())
        if res.get("ok"):
            return str(res["result"])
    except Exception as e:
        return f"Err ({str(e)[:20]})"
    return "N/A"

def check_manual_command():
    if not TG_BOT_TOKEN or not TG_CHAT_ID:
        return False
    try:
        res = json.loads(urllib.request.urlopen(f"{TG_API}/getUpdates", timeout=15).read().decode())
        for upd in res.get("result", []):
            msg = upd.get("message") or {}
            cid = str(msg.get("chat", {}).get("id", ""))
            txt = (msg.get("text") or "").strip().upper()
            if cid == str(TG_CHAT_ID) and txt in ["REPORT", "STATUS", "JARVIS", "/STATUS", "/REPORT"]:
                uid = upd["update_id"]
                urllib.request.urlopen(f"{TG_API}/getUpdates?offset={uid + 1}", timeout=10)
                return True
    except Exception:
        pass
    return False

def build_report(now_ist):
    subs = get_tg_subscribers()
    lines = [
        f"J.A.R.V.I.S. COMMAND REPORT ({now_ist.strftime('%d %b %Y, %I:%M %p')} IST)",
        "----------------------------------------",
        f"Telegram Channel ({TG_CHANNEL_ID}): {subs} subscribers",
        ""
    ]
    for label, repo in REPOS:
        health, last_run = get_repo_status(repo)
        total, pstate = get_repo_counts(repo)
        lines.append(f"[{health}] {label}")
        lines.append(f"  - Total Live Assets: {total}")
        lines.append(f"  - Queue State: {pstate}")
        lines.append(f"  - Last Engine Check: {last_run}")
        lines.append("")

    lines.append("Quick Check Dashboards:")
    lines.append("- Blogger Stats: " + make_url("www" + DOT + "blogger" + DOT + "com"))
    lines.append("- Gumroad Sales: " + make_url("app" + DOT + "gumroad" + DOT + "com", "dashboard"))
    lines.append("\nReply REPORT anytime for an instant re-scan.")
    return "\n".join(lines)

def main():
    ist = datetime.timezone(datetime.timedelta(hours=5, minutes=30))
    now_ist = datetime.datetime.now(ist)
    today_str = now_ist.strftime("%Y-%m-%d")

    state = {}
    if os.path.exists("jarvis_state.json"):
        with open("jarvis_state.json", "r", encoding="utf-8") as f:
            state = json.load(f)

    manual_req = check_manual_command()
    is_evening_briefing = (now_ist.hour >= 20 and state.get("last_daily_report") != today_str)
    is_dispatch = (os.environ.get("GITHUB_EVENT_NAME") == "workflow_dispatch")

    if not (manual_req or is_evening_briefing or is_dispatch):
        print("No command or scheduled briefing due right now.")
        return

    report = build_report(now_ist)
    payload = json.dumps({"chat_id": TG_CHAT_ID, "text": report}).encode("utf-8")
    req = urllib.request.Request(f"{TG_API}/sendMessage", data=payload, headers={"Content-Type": "application/json"})
    urllib.request.urlopen(req, timeout=20)

    if is_evening_briefing:
        state["last_daily_report"] = today_str
        with open("jarvis_state.json", "w", encoding="utf-8") as f:
            json.dump(state, f, indent=2)

    print("J.A.R.V.I.S. report dispatched.")

main()
