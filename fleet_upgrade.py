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
        sha = gh_req(f"repos/{OWNER}/{repo}/contents/{filepath}").get("sha")
    except urllib.error.HTTPError as e:
        if e.code != 404:
            raise
    payload = {"message": msg, "content": base64.b64encode(content_str.encode("utf-8")).decode("ascii")}
    if sha:
        payload["sha"] = sha
    gh_req(f"repos/{OWNER}/{repo}/contents/{filepath}", method="PUT", payload=payload)
    print(f"Updated {repo}/{filepath}")

def patch_workflow(repo, min_ist_hour):
    wfs = gh_req(f"repos/{OWNER}/{repo}/actions/workflows").get("workflows", [])
    active = [w for w in wfs if w.get("state") == "active" and "pages" not in w.get("name", "").lower()]
    if not active:
        return
    wf_path = active[0]["path"]
    yml = base64.b64decode(gh_req(f"repos/{OWNER}/{repo}/contents/{wf_path}")["content"]).decode("utf-8")
    if "Check IST schedule window" in yml:
        return
    gate = (
        f"      - name: Check IST schedule window\n"
        f"        id: time_gate\n"
        f"        run: |\n"
        f"          IST_HOUR=$(TZ='Asia/Kolkata' date +%H)\n"
        f"          if [ \"${{{{ github.event_name }}}}\" = \"workflow_dispatch\" ] || [ \"$IST_HOUR\" -ge {min_ist_hour} ]; then\n"
        f"            echo \"can_generate=true\" >> $GITHUB_OUTPUT\n"
        f"          else\n"
        f"            echo \"can_generate=false\" >> $GITHUB_OUTPUT\n"
        f"          fi\n\n"
    )
    lines, out, done, i = yml.splitlines(keepends=True), [], False, 0
    while i < len(lines):
        if "- name:" in lines[i]:
            blk = [lines[i]]
            j = i + 1
            while j < len(lines) and not lines[j].lstrip().startswith("- name:"):
                blk.append(lines[j])
                j += 1
            s = "".join(blk)
            if ("run_daily.py" in s or "radar_daily.py" in s) and not done:
                out.append(gate)
                done = True
                for b in blk:
                    out.append(b)
                    if b.strip() == "env:":
                        out.append("          CAN_GENERATE: ${{ steps.time_gate.outputs.can_generate }}\n")
            else:
                out.extend(blk)
            i = j
        else:
            out.append(lines[i])
            i += 1
    push_file(repo, wf_path, "".join(out), f"Add {min_ist_hour}:00 IST schedule gate")

def patch_script(repo, script_path):
    code = base64.b64decode(gh_req(f"repos/{OWNER}/{repo}/contents/{script_path}")["content"]).decode("utf-8")
    orig = code
    if "CAN_GENERATE" not in code and 'if pending.get("date") ==' in code:
        idx = code.index('if pending.get("date") ==')
        end_if = code.index("return\n", idx) + len("return\n")
        guard = '\n    if os.environ.get("CAN_GENERATE", "true").strip().lower() != "true":\n        print("Outside IST schedule window.")\n        return\n'
        code = code[:end_if] + guard + code[end_if:]
    if repo == "euro-uk-hq" and "portrait" not in code:
        code = code.replace(
            'not u.lower().endswith(".svg")',
            'not any(b in u.lower() for b in [".svg",".pdf","logo","icon","map","flag","portrait","headshot"])'
        )
    if code != orig:
        push_file(repo, script_path, code, "Enforce IST schedule gate & image quality filter")

def main():
    assert GH_PAT, "GH_PAT secret missing!"
    for repo, hr, scr in [
        ("women-lifestyle-hq", 7, "run_daily.py"),
        ("euro-uk-hq", 13, "run_daily.py"),
        ("smart-tools-vault", 14, "run_daily.py"),
        ("uk-eu-radar", 13, "radar_daily.py")
    ]:
        patch_workflow(repo, hr)
        patch_script(repo, scr)

    if TG_BOT_TOKEN and TG_CHAT_ID:
        msg = "J.A.R.V.I.S. FLEET UPGRADE COMPLETE: IST schedule gates & non-overlap guards active across all engines."
        req = urllib.request.Request(
            f"{TG_API}/sendMessage",
            data=json.dumps({"chat_id": TG_CHAT_ID, "text": msg}).encode("utf-8"),
            headers={"Content-Type": "application/json"}
        )
        urllib.request.urlopen(req, timeout=20)

main()
