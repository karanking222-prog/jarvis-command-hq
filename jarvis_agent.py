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
    ("Smart Desk Tools Factory", "smart-tools-vault"),
    ("UK/EU Contract & Grant Radar", "uk-eu-radar"),
    ("UK/EU RapidAPI Data Engine", "uk-eu-data-api")
]

def gh_request(path, method="GET", payload=None):
    url = GH_API + SLASH + path.lstrip(SLASH)
    data = json.dumps(payload).encode("utf-8") if payload is not None else None
    req = urllib.request.Request(url, data=data, method=method, headers={
        "Authorization": f"Bearer {GH_PAT}",
        "Accept": "application/vnd.github+json",
        "User-Agent": "JarvisCommandAgent",
        "Content-Type": "application/json"
    })
    with urllib.request.urlopen(req, timeout=20) as r:
        raw = r.read().decode()
        return json.loads(raw) if raw else {}

def send_tg(text):
    if not TG_BOT_TOKEN or not TG_CHAT_ID:
        return
    payload = json.dumps({"chat_id": TG_CHAT_ID, "text": text}).encode("utf-8")
    req = urllib.request.Request(f"{TG_API}/sendMessage", data=payload, headers={"Content-Type": "application/json"})
    urllib.request.urlopen(req, timeout=20)

def trigger_repo_workflow(repo):
    try:
        wfs = gh_request(f"repos/{OWNER}/{repo}/actions/workflows").get("workflows", [])
        active_wfs = [w for w in wfs if w.get("state") == "active" and "pages" not in w.get("name", "").lower()]
        if not active_wfs:
            return False
        wf_id = active_wfs[0]["id"]
        gh_request(f"repos/{OWNER}/{repo}/actions/workflows/{wf_id}/dispatches", method="POST", payload={"ref": "main"})
        return True
    except Exception as e:
        print(f"Dispatch failed for {repo}:", e)
        return False

def get_repo_status(repo, state, auto_healed_list):
    try:
        runs = gh_request(f"repos/{OWNER}/{repo}/actions/runs?per_page=1").get("workflow_runs", [])
        if not runs:
            return "NO RUNS", "Never triggered"
        latest = runs[0]
        run_id = str(latest.get("id", ""))
        status = latest.get("status", "")
        conclusion = latest.get("conclusion") or status
        created = latest.get("created_at", "")[:16].replace("T", " ")

        healed_runs = state.setdefault("healed_run_ids", [])
        if conclusion in ["failure", "cancelled", "timed_out"] and run_id not in healed_runs:
            if trigger_repo_workflow(repo):
                healed_runs.append(run_id)
                state["healed_run_ids"] = healed_runs[-40:]
                auto_healed_list.append(repo)
                return "AUTO-HEALING", created + " UTC (Restarted)"

        if conclusion == "success":
            icon = "GREEN"
        elif status in ["in_progress", "queued"]:
            icon = "RUNNING"
        else:
            icon = f"ALERT ({conclusion})"
        return icon, created + " UTC"
    except Exception as e:
        return "ERROR", str(e)[:40]

def get_repo_counts(repo):
    if repo == "uk-eu-data-api":
        return 3, "3 Live JSON Endpoints (Auto)"
    total = 0
    pending_state = "Idle"
    try:
        hist_file = gh_request(f"repos/{OWNER}/{repo}/contents/history.json")
        raw = base64.b64decode(hist_file["content"]).decode("utf-8")
        data = json.loads(raw)
        if isinstance(data, list):
            total = len(data)
        elif isinstance(data, dict):
            total = len(data.get("tools", []))
    except Exception:
        total = 0

    try:
        pend_file = gh_request(f"repos/{OWNER}/{repo}/contents/pending_post.json")
        raw_p = base64.b64decode(pend_file["content"]).decode("utf-8")
        pdata = json.loads(raw_p)
        st = pdata.get("status", "unknown")
        title = pdata.get("title", "")[:34]
        if st == "pending":
            pending_state = f"WAITING YES ({title})"
        else:
            pending_state = f"Published ({title})"
    except Exception:
        pending_state = "Idle"
    return total, pending_state

def get_tg_subscribers():
    if not TG_BOT_TOKEN or not TG_CHANNEL_ID:
        return None
    try:
        url = f"{TG_API}/getChatMemberCount?chat_id={TG_CHANNEL_ID}"
        res = json.loads(urllib.request.urlopen(url, timeout=15).read().decode())
        if res.get("ok"):
            return int(res["result"])
    except Exception:
        pass
    return None

def check_manual_commands(state):
    if not TG_BOT_TOKEN or not TG_CHAT_ID:
        return None
    last_msg_id = int(state.get("last_cmd_msg_id", 0))
    try:
        res = json.loads(urllib.request.urlopen(f"{TG_API}/getUpdates", timeout=15).read().decode())
        cmd_found = None
        newest_id = last_msg_id
        for upd in res.get("result", []):
            msg = upd.get("message") or {}
            cid = str(msg.get("chat", {}).get("id", ""))
            mid = int(msg.get("message_id", 0))
            txt = (msg.get("text") or "").strip().upper()
            if cid == str(TG_CHAT_ID) and mid > last_msg_id:
                if txt in ["REPORT", "STATUS", "JARVIS", "/STATUS", "/REPORT"]:
                    cmd_found = "REPORT"
                    newest_id = max(newest_id, mid)
                elif txt in ["RETRY", "ASSEMBLE", "/RETRY"]:
                    cmd_found = "RETRY"
                    newest_id = max(newest_id, mid)
        if newest_id > last_msg_id:
            state["last_cmd_msg_id"] = newest_id
        return cmd_found
    except Exception:
        pass
    return None

def build_report(now_ist, state, auto_healed_list):
    subs = get_tg_subscribers()
    prev_subs = state.get("last_subs")
    if subs is not None:
        diff = subs - prev_subs if isinstance(prev_subs, int) else 0
        diff_str = f" (+{diff} today)" if diff > 0 else ""
        sub_line = f"Telegram Channel ({TG_CHANNEL_ID}): {subs} subscribers{diff_str}"
        state["last_subs"] = subs
    else:
        sub_line = f"Telegram Channel ({TG_CHANNEL_ID}): N/A"

    lines = [
        f"J.A.R.V.I.S. COMMAND REPORT ({now_ist.strftime('%d %b %Y, %I:%M %p')} IST)",
        "----------------------------------------",
        sub_line,
        ""
    ]

    milestones = []
    for label, repo in REPOS:
        health, last_run = get_repo_status(repo, state, auto_healed_list)
        total, pstate = get_repo_counts(repo)
        lines.append(f"[{health}] {label}")
        lines.append(f"  - Total Live Assets: {total}")
        lines.append(f"  - Queue State: {pstate}")
        lines.append(f"  - Last Engine Check: {last_run}")
        lines.append("")

        if repo == "women-lifestyle-hq" and total >= 10:
            milestones.append("MILESTONE UNLOCKED: Apply to Amazon Associates India for Pothigai Edit!")
        if repo == "euro-uk-hq" and total >= 10:
            milestones.append("MILESTONE UNLOCKED: Reapply to PartnerStack & Impact.com for Euro & UK Smart Desk!")
        if repo == "euro-uk-hq" and total >= 15:
            milestones.append("MILESTONE UNLOCKED: Apply to Google AdSense for Euro & UK Smart Desk!")

    if milestones:
        lines.append("AFFILIATE MILESTONE ALERTS:")
        for m in milestones:
            lines.append("- " + m)
        lines.append("")

    lines.append("Quick Check Dashboards:")
    lines.append("- Blogger Stats: " + make_url("www" + DOT + "blogger" + DOT + "com"))
    lines.append("- Gumroad Sales: " + make_url("app" + DOT + "gumroad" + DOT + "com", "dashboard"))
    lines.append("- RapidAPI Studio: " + make_url("rapidapi" + DOT + "com", "studio"))
    lines.append("\nCommands: Reply REPORT (live scan) or RETRY (force-run all 5 engines).")
    return "\n".join(lines)

def main():
    ist = datetime.timezone(datetime.timedelta(hours=5, minutes=30))
    now_ist = datetime.datetime.now(ist)
    today_str = now_ist.strftime("%Y-%m-%d")

    state = {}
    if os.path.exists("jarvis_state.json"):
        with open("jarvis_state.json", "r", encoding="utf-8") as f:
            state = json.load(f)

    cmd = check_manual_commands(state)
    if cmd == "RETRY":
        for _, repo in REPOS:
            trigger_repo_workflow(repo)
        send_tg("J.A.R.V.I.S.: Assembled and triggered all 5 engines now. Approval drafts incoming shortly.")

    auto_healed = []
    report = build_report(now_ist, state, auto_healed)

    if auto_healed:
        names = ", ".join(auto_healed)
        send_tg(f"J.A.R.V.I.S. AUTO-HEAL: Detected failure in [{names}] and restarted automatically. Final approval draft will arrive in Telegram once finished.")

    is_evening_briefing = (now_ist.hour >= 20 and state.get("last_daily_report") != today_str)

    if cmd in ["REPORT", "RETRY"] or is_evening_briefing:
        send_tg(report)
        if is_evening_briefing:
            state["last_daily_report"] = today_str

    with open("jarvis_state.json", "w", encoding="utf-8") as f:
        json.dump(state, f, indent=2)

    print("J.A.R.V.I.S. check complete.")

main()
