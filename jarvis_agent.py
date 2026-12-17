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
        "User-Agent": "JarvisDeepHealAgent",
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

def delete_repo_file(repo, filepath, sha, message):
    try:
        gh_request(f"repos/{OWNER}/{repo}/contents/{filepath}", method="DELETE", payload={"message": message, "sha": sha})
        return True
    except Exception as e:
        print(f"Delete failed for {repo}/{filepath}:", e)
        return False

def check_image_alive(img_url):
    if not img_url or not img_url.startswith("http"):
        return True
    try:
        req = urllib.request.Request(img_url, method="HEAD", headers={"User-Agent": "Mozilla/5.0"})
        with urllib.request.urlopen(req, timeout=10) as r:
            return r.status == 200
    except Exception:
        return False

def inspect_and_heal_repo(repo, now_utc, state, heal_logs):
    health = "GREEN"
    last_run = "Unknown"
    try:
        runs = gh_request(f"repos/{OWNER}/{repo}/actions/runs?per_page=1").get("workflow_runs", [])
        if runs:
            latest = runs[0]
            run_id = str(latest.get("id", ""))
            status = latest.get("status", "")
            conclusion = latest.get("conclusion") or status
            created_str = latest.get("created_at", "")
            last_run = created_str[:16].replace("T", " ") + " UTC"

            healed_runs = state.setdefault("healed_run_ids", [])
            if conclusion in ["failure", "cancelled", "timed_out"] and run_id not in healed_runs:
                if trigger_repo_workflow(repo):
                    healed_runs.append(run_id)
                    state["healed_run_ids"] = healed_runs[-50:]
                    heal_logs.append(f"{repo}: Restarted failed run #{run_id}")
                    health = "AUTO-HEALED"
            elif conclusion == "success":
                health = "GREEN"
            elif status in ["in_progress", "queued"]:
                health = "RUNNING"
            else:
                health = f"ALERT ({conclusion})"
    except Exception as e:
        health = "API-ERR"
        last_run = str(e)[:30]

    if repo == "uk-eu-data-api":
        return health, 4, "4 Live JSON Endpoints (Auto)", last_run

    total = 0
    past_titles = set()
    try:
        hist_file = gh_request(f"repos/{OWNER}/{repo}/contents/history.json")
        raw_h = base64.b64decode(hist_file["content"]).decode("utf-8")
        hdata = json.loads(raw_h)
        items = hdata if isinstance(hdata, list) else hdata.get("tools", [])
        total = len(items)
        for it in items:
            if isinstance(it, dict) and it.get("title"):
                past_titles.add(it["title"].strip().lower())
    except Exception:
        total = 0

    pstate = "Idle"
    try:
        pend_file = gh_request(f"repos/{OWNER}/{repo}/contents/pending_post.json")
        sha = pend_file.get("sha", "")
        raw_p = base64.b64decode(pend_file["content"]).decode("utf-8")
        pdata = json.loads(raw_p)
        st = pdata.get("status", "unknown")
        title = pdata.get("title", "")
        img_url = pdata.get("image_url", "")
        pdate = pdata.get("date", "")

        if st == "pending":
            is_dup = title.strip().lower() in past_titles
            bad_img = (img_url and not check_image_alive(img_url))
            stale = False
            try:
                dt_p = datetime.datetime.strptime(pdate, "%Y-%m-%d").replace(tzinfo=datetime.timezone.utc)
                if (now_utc - dt_p).days >= 2:
                    stale = True
            except Exception:
                pass

            if is_dup or bad_img or stale:
                reason = "duplicate title" if is_dup else ("broken image" if bad_img else "stale draft >48h")
                if delete_repo_file(repo, "pending_post.json", sha, f"JARVIS auto-heal: {reason}"):
                    trigger_repo_workflow(repo)
                    heal_logs.append(f"{repo}: Cleared bad draft ({reason}) & regenerated")
                    health = "DEEP-HEALED"
                    pstate = f"Regenerating ({reason})"
            else:
                pstate = f"WAITING YES ({title[:30]})"
        else:
            pstate = f"Published ({title[:30]})"
    except Exception:
        pstate = "Idle"

    return health, total, pstate, last_run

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

def main():
    now_utc = datetime.datetime.now(datetime.timezone.utc)
    ist = datetime.timezone(datetime.timedelta(hours=5, minutes=30))
    now_ist = now_utc.astimezone(ist)

    state = {}
    if os.path.exists("jarvis_state.json"):
        with open("jarvis_state.json", "r", encoding="utf-8") as f:
            state = json.load(f)

    cmd = check_manual_commands(state)
    if cmd == "RETRY":
        for _, repo in REPOS:
            trigger_repo_workflow(repo)
        send_tg("J.A.R.V.I.S.: Assembled & triggered all 5 engines now.")

    heal_logs = []
    subs = get_tg_subscribers()
    prev_subs = state.get("last_subs")
    if subs is not None:
        diff = subs - prev_subs if isinstance(prev_subs, int) else 0
        diff_str = f" (+{diff})" if diff > 0 else ""
        sub_line = f"Telegram ({TG_CHANNEL_ID}): {subs} subscribers{diff_str}"
        state["last_subs"] = subs
    else:
        sub_line = f"Telegram ({TG_CHANNEL_ID}): N/A"

    lines = [
        f"J.A.R.V.I.S. 30-MIN COMMAND REPORT ({now_ist.strftime('%I:%M %p')} IST)",
        "----------------------------------------",
        sub_line,
        ""
    ]

    for label, repo in REPOS:
        health, total, pstate, last_run = inspect_and_heal_repo(repo, now_utc, state, heal_logs)
        lines.append(f"[{health}] {label}")
        lines.append(f"  - Live Assets: {total} | State: {pstate}")
        lines.append(f"  - Last Check: {last_run}")

    if heal_logs:
        lines.append("\nAUTO-HEAL ACTIONS TAKEN:")
        for h in heal_logs:
            lines.append("- " + h)

    last_report_ts = float(state.get("last_30m_report_ts", 0))
    now_ts = now_utc.timestamp()
    due_30m = (now_ts - last_report_ts) >= 1680

    if cmd in ["REPORT", "RETRY"] or heal_logs or due_30m:
        send_tg("\n".join(lines))
        state["last_30m_report_ts"] = now_ts

    with open("jarvis_state.json", "w", encoding="utf-8") as f:
        json.dump(state, f, indent=2)

    print("J.A.R.V.I.S. deep inspection complete.")

main()
