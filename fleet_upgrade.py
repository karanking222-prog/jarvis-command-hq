import os, json, base64, urllib.request, urllib.error

GH_PAT = os.environ.get("GH_PAT", "").strip()
TG_BOT_TOKEN = os.environ.get("TG_BOT_TOKEN", "").strip()
TG_CHAT_ID = os.environ.get("TG_CHAT_ID", "").strip()
OWNER = "karanking222-prog"

SLASH, COLON, DOT = chr(47), chr(58), chr(46)
def make_url(*parts):
    return "https" + COLON + SLASH + SLASH + SLASH.join(parts)

GH_API = make_url("api" + DOT + "github" + DOT + "com")
TG_API = make_url("api" + DOT + "telegram" + DOT + "org", "bot" + TG_BOT_TOKEN)

def gh_req(path, method="GET", payload=None):
    url = GH_API + SLASH + path.lstrip(SLASH)
    data = json.dumps(payload).encode("utf-8") if payload is not None else None
    req = urllib.request.Request(url, data=data, method=method, headers={
        "Authorization": f"Bearer {GH_PAT}",
        "Accept": "application/vnd.github+json",
        "User-Agent": "JarvisFleetUpgrader",
        "Content-Type": "application/json"
    })
    with urllib.request.urlopen(req, timeout=25) as r:
        raw = r.read().decode()
        return json.loads(raw) if raw else {}

def push_file(repo, filepath, content_str, msg):
    sha = None
    try:
        existing = gh_req(f"repos/{OWNER}/{repo}/contents/{filepath}")
        sha = existing.get("sha")
    except urllib.error.HTTPError as e:
        if e.code != 404:
            raise
    payload = {
        "message": msg,
        "content": base64.b64encode(content_str.encode("utf-8")).decode("ascii")
    }
    if sha:
        payload["sha"] = sha
    gh_req(f"repos/{OWNER}/{repo}/contents/{filepath}", method="PUT", payload=payload)
    print(f"Pushed {repo}/{filepath}")

def patch_workflow_ist_gate(repo, min_ist_hour):
    wfs = gh_req(f"repos/{OWNER}/{repo}/actions/workflows").get("workflows", [])
    active = [w for w in wfs if w.get("state") == "active" and "pages" not in w.get("name", "").lower()]
    if not active:
        print(f"No active workflow in {repo}")
        return
    wf_path = active[0]["path"]
    fobj = gh_req(f"repos/{OWNER}/{repo}/contents/{wf_path}")
    yml = base64.b64decode(fobj["content"]).decode("utf-8")

    if "Check IST schedule window" in yml:
        print(f"{repo}/{wf_path} already gated.")
        return

    gate_block = (
        f"      - name: Check IST schedule window\n"
        f"        id: time_gate\n"
        f"        run: |\n"
        f"          IST_HOUR=$(TZ='Asia/Kolkata' date +%H)\n"
        f"          echo \"Current IST Hour: $IST_HOUR\"\n"
        f"          if [ \"${{{{ github.event_name }}}}\" = \"workflow_dispatch\" ] || [ \"$IST_HOUR\" -ge {min_ist_hour} ]; then\n"
        f"            echo \"can_generate=true\" >> $GITHUB_OUTPUT\n"
        f"          else\n"
        f"            echo \"can_generate=false\" >> $GITHUB_OUTPUT\n"
        f"          fi\n\n"
    )

    lines = yml.splitlines(keepends=True)
    final_lines = []
    inserted = False
    i = 0
    while i < len(lines):
        if "- name:" in lines[i]:
            block = [lines[i]]
            j = i + 1
            while j < len(lines) and not lines[j].lstrip().startswith("- name:"):
                block.append(lines[j])
                j += 1
            block_str = "".join(block)
            if ("run_daily.py" in block_str or "radar_daily.py" in block_str) and not inserted:
                final_lines.append(gate_block)
                inserted = True
                patched_block = []
                for bl in block:
                    patched_block.append(bl)
                    if bl.strip() == "env:":
                        patched_block.append("          CAN_GENERATE: ${{ steps.time_gate.outputs.can_generate }}\n")
                final_lines.extend(patched_block)
            else:
                final_lines.extend(block)
            i = j
        else:
            final_lines.append(lines[i])
            i += 1

    push_file(repo, wf_path, "".join(final_lines), f"Add {min_ist_hour}:00 IST schedule gate")

POTHIGAI_APPROVE = '''import os, sys, subprocess, json, smtplib, datetime
from email.mime.text import MIMEText
from email.mime.multipart import MIMEMultipart

subprocess.check_call([sys.executable, "-m", "pip", "install", "-q", "requests"])
import requests

def send_to_blogger(title, html_body):
    smtp_user = os.environ.get("SMTP_USER", "").strip()
    smtp_pass = os.environ.get("SMTP_PASS", "").strip()
    smtp_from = os.environ.get("SMTP_FROM", "").strip()
    blogger_email = os.environ.get("BLOGGER_DRAFT_EMAIL", "").strip()
    msg = MIMEMultipart("alternative")
    msg["Subject"] = title
    msg["From"] = smtp_from
    msg["To"] = blogger_email
    msg.attach(MIMEText(html_body, "html"))
    smtp_host = "smtp-relay" + chr(46) + "brevo" + chr(46) + "com"
    with smtplib.SMTP(smtp_host, 587, timeout=30) as server:
        server.starttls()
        server.login(smtp_user, smtp_pass)
        server.sendmail(smtp_from, [blogger_email], msg.as_string())

def send_telegram_msg(text):
    token = os.environ.get("TG_BOT_TOKEN", "").strip()
    chat_id = os.environ.get("TG_CHAT_ID", "").strip()
    url = "https:" + chr(47) + chr(47) + "api" + chr(46) + "telegram" + chr(46) + "org" + chr(47) + "bot" + token + chr(47) + "sendMessage"
    requests.post(url, json={"chat_id": chat_id, "text": text}, timeout=20)

def check_telegram_approved(prompt_message_id):
    token = os.environ.get("TG_BOT_TOKEN", "").strip()
    chat_id = str(os.environ.get("TG_CHAT_ID", "")).strip()
    url = "https:" + chr(47) + chr(47) + "api" + chr(46) + "telegram" + chr(46) + "org" + chr(47) + "bot" + token + chr(47) + "getUpdates"
    resp = requests.get(url, timeout=20).json()
    for update in resp.get("result", []):
        msg = update.get("message", {})
        if str(msg.get("chat", {}).get("id", "")) == chat_id and msg.get("message_id", 0) > prompt_message_id:
            if msg.get("text", "").strip().lower() in ["yes", "approve", "ok", "publish", "y"]:
                return True
    return False

def record_in_history(title, topic, image_url):
    history = []
    if os.path.exists("history.json"):
        try:
            with open("history.json", "r", encoding="utf-8") as f:
                history = json.load(f)
        except Exception:
            history = []
    ist = datetime.timezone(datetime.timedelta(hours=5, minutes=30))
    today_ist = datetime.datetime.now(ist).strftime("%Y-%m-%d")
    history.append({"date": today_ist, "title": title, "topic": topic, "image_url": image_url})
    with open("history.json", "w", encoding="utf-8") as f:
        json.dump(history, f, ensure_ascii=False, indent=2)
    return len(history)

def main():
    if not os.path.exists("pending_post.json"):
        return
    with open("pending_post.json", "r", encoding="utf-8") as f:
        data = json.load(f)
    if data.get("status") != "pending":
        return
    if check_telegram_approved(data.get("prompt_message_id", 0)):
        send_to_blogger(data["title"], data["html_body"])
        data["status"] = "published"
        with open("pending_post.json", "w", encoding="utf-8") as f:
            json.dump(data, f, ensure_ascii=False, indent=2)
        total_posts = record_in_history(data["title"], data.get("topic", ""), data.get("image_url", ""))
        send_telegram_msg(f"Published Live! (Post #{total_posts})\\n\\n{data['title']} is now live on Pothigai Edit!")

main()
'''

POTHIGAI_DAILY = '''import os, json, re, random, datetime, subprocess, sys, urllib.request, urllib.parse

subprocess.check_call([sys.executable, "-m", "pip", "install", "-q", "google-genai", "groq"])
from google import genai
from groq import Groq

def host(rev):
    return "https" + chr(58) + chr(47) + chr(47) + rev[::-1]

TG_HOST = host("gro.margelet.ipa")
MYN_HOST = host("moc.artnym.www")
NYK_HOST = host("moc.noihsafaakyn.www")
FLP_HOST = host("moc.trakpilf.www")
AMZ_HOST = host("ni.nozama.www")
WIKI_API = host("gro.aidemikiw.snommoc") + "/w/api.php"
FALLBACK_IMG = host("gro.aidemikiw.daolpu") + "/wikipedia/commons/thumb/a/a3/Cotton_fabric.jpg/900px-Cotton_fabric.jpg"

TOPICS = [
    ("Breathable cotton-linen dupattas for daily office commutes under 999", "cotton dupatta", "cotton scarf"),
    ("Lightweight block-print cotton tote bags for everyday work carry under 999", "tote bag", "tote bag"),
    ("Sweat-wicking cotton ankle socks for long walking commutes under 499", "cotton socks", "socks"),
    ("Wide-brim foldable cotton sun hats for harsh Indian afternoon commutes", "sun hat", "sun hat"),
    ("Soft mulmul cotton scarves for sun and dust protection on two-wheelers", "cotton scarf", "scarf"),
    ("Minimalist sweat-resistant everyday watch straps for humid weather", "watch strap", "wristwatch"),
    ("Breathable bamboo-cotton handkerchiefs and face towels for oily skin", "face towel", "towel"),
    ("Pure cotton nightsuits with pockets for hot Indian summer nights under 999", "cotton nightsuit", "cotton pajamas"),
    ("Lightweight canvas crossbody slings for hands-free errands under 799", "sling bag", "handbag"),
    ("Handloom cotton straight-fit office kurtas under 999 for all-day comfort", "cotton kurta", "cotton kurta"),
    ("Breathable cotton palazzo pants with deep pockets under 799", "cotton palazzo", "wide leg trousers"),
    ("Compact UV-protection foldable umbrellas for sudden monsoon showers under 699", "folding umbrella", "umbrella"),
    ("Non-tarnish minimalist daily-wear stud earrings for sensitive ears under 499", "stud earrings", "earrings"),
    ("Leak-proof insulated stainless steel water bottles for office bags under 799", "steel water bottle", "water bottle"),
    ("Soft cotton hair scrunchies and claw clips that prevent breakage under 399", "hair scrunchies", "hair scrunchie")
]
BANNED = ["delve", "elevate", "game-changer", "game changer", "unlock", "tapestry", "testament"]

def load_json(path, default):
    if os.path.exists(path):
        with open(path, "r", encoding="utf-8") as f:
            return json.load(f)
    return default

