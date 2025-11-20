# jarvis_upgrade.py
# Ultimate Jarvis upgrade: full-screen UI, emotion mode, reminders, memory, Termux optional support
from flask import Flask, request, render_template_string, send_file
import os, time, socket, threading, json, datetime, subprocess, random, tempfile
import requests
import pygame

# ---------------------- CONFIG ----------------------
pygame.mixer.init()
APP = Flask(__name__)
VOICE_FILE = "/data/data/ru.iiec.pydroid3/files/jarvis_voice.mp3"
MEMORY_FILE = "/storage/emulated/0/Jarvis_upgrade_memory.json"
if not os.path.exists(os.path.dirname(MEMORY_FILE)):
    try: os.makedirs(os.path.dirname(MEMORY_FILE))
    except: pass

# default memory shape
memory = {"history": [], "preferences": {}, "reminders": [], "name": "Boss", "mood_history": []}
try:
    if os.path.exists(MEMORY_FILE):
        with open(MEMORY_FILE,"r") as f:
            memory = json.load(f)
except Exception as e:
    print("Memory load error:", e)

def save_memory():
    try:
        with open(MEMORY_FILE,"w") as f:
            json.dump(memory, f)
    except Exception as e:
        print("Memory save error:", e)

# ---------------------- UTIL ----------------------
def internet_is_on(host="8.8.8.8", port=53, timeout=1):
    try:
        socket.setdefaulttimeout(timeout)
        s = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
        s.connect((host, port))
        s.close()
        return True
    except Exception:
        return False

def play_audio_blocking(path):
    try:
        pygame.mixer.music.load(path)
        pygame.mixer.music.play()
        while pygame.mixer.music.get_busy():
            time.sleep(0.1)
    except Exception as e:
        print("Audio play error:", e)

# ---------------------- TTS ----------------------
# We'll prefer the male voice via the Streamelements API ("Brian") as used before.
TTS_MALE_URL = "https://api.streamelements.com/kappa/v2/speech?voice=Brian&text="

def speak_online(text):
    try:
        url = TTS_MALE_URL + requests.utils.quote(text)
        audio_data = requests.get(url, timeout=15).content
        tmp = tempfile.NamedTemporaryFile(delete=False, suffix=".mp3")
        tmp.write(audio_data); tmp.close()
        play_audio_blocking(tmp.name)
        try: os.remove(tmp.name)
        except: pass
    except Exception as e:
        print("speak_online error:", e)

def speak_offline_termux(text):
    try:
        # Try to use termux-tts-speak if Termux + termux-api installed (optional)
        cmd = f'termux-tts-speak "{text.replace("\"","\\\"")}"'
        rc = os.system(cmd)
        return rc == 0
    except Exception as e:
        print("termux tts error:", e)
        return False

def speak(text):
    personality = ["Right away.", "Of course.", "Here you go.", "At your service."]
    full = random.choice(personality) + " " + str(text)
    # store memory and mood
    memory['history'].append({"time": str(datetime.datetime.now()), "text": full})
    # keep mood_history small
    memory['mood_history'] = memory.get('mood_history', [])[-20:]
    save_memory()
    # choose method
    if internet_is_on():
        speak_online(full)
        return
    # offline fallback
    if speak_offline_termux(full):
        return
    # final attempt online (may fail)
    try:
        speak_online(full)
    except Exception as e:
        print("TTS all failed:", e)

# ---------------------- REMINDERS ----------------------
def set_reminder(task, minutes):
    ts = time.time() + minutes*60
    memory['reminders'].append({"task":task,"time":ts})
    save_memory()

def check_reminders_loop():
    while True:
        now = time.time()
        changed = False
        for r in memory['reminders'][:]:
            if now >= r['time']:
                speak(f"Reminder: {r['task']}")
                memory['reminders'].remove(r)
                changed = True
        if changed:
            save_memory()
        time.sleep(5)

# ---------------------- EMOTION / MOOD SIMPLE HEURISTIC ----------------------
MOOD_KEYWORDS = {
    "happy": ["thanks","great","good","awesome","nice","love","happy"],
    "sad": ["sad","tired","hate","angry","upset","mad","bored"],
    "stressed": ["busy","stress","stressed","worried","anxious"],
}
def estimate_mood_from_text(text):
    txt = text.lower()
    scores = {"happy":0,"sad":0,"stressed":0}
    for mood, kws in MOOD_KEYWORDS.items():
        for k in kws:
            if k in txt:
                scores[mood]+=1
    # choose top
    mood = max(scores, key=lambda k: scores[k])
    # store small history
    memory.setdefault("mood_history",[]).append({"time":str(datetime.datetime.now()),"mood":mood,"text":text})
    memory["mood_history"] = memory["mood_history"][-50:]
    save_memory()
    return mood, scores

def get_overall_mood():
    hist = memory.get("mood_history",[])
    if not hist: return "neutral"
    counts = {}
    for h in hist[-20:]:
        counts[h['mood']] = counts.get(h['mood'],0)+1
    return max(counts, key=counts.get)

# ---------------------- NOTIFICATION READER (OPTIONAL Termux) ----------------------
def read_notifications_termux():
    # requires termux-api
    try:
        out = subprocess.check_output(["termux-notification-list"], stderr=subprocess.STDOUT).decode("utf8")
        return out
    except Exception as e:
        return None

# ---------------------- SAFE CHECK (limitations) ----------------------
def check_safety(cmd):
    forbidden = ["delete","format","shutdown","factory reset","wipe","send sms","call"]
    for w in forbidden:
        if w in cmd.lower():
            return False
    return True

# ---------------------- CORE COMMANDS (adaptive) ----------------------
def handle_command_text(cmd):
    if not cmd or not cmd.strip():
        return "Say something or press Speak."

    # quick mood estimation
    mood, scores = estimate_mood_from_text(cmd)

    if not check_safety(cmd):
        return "Action blocked by safety rules."

    # reminder parsing: "remind me to X in N minutes"
    if "remind me to" in cmd and " in " in cmd:
        try:
            left,right = cmd.split(" in ",1)
            task = left.replace("remind me to","").strip()
            minutes = int(right.split()[0])
            set_reminder(task, minutes)
            return f"Reminder set for '{task}' in {minutes} minutes."
        except:
            return "Couldn't parse reminder. Example: remind me to drink water in 20 minutes."

    # standard commands
    l = cmd.lower()
    memory.setdefault("preferences",{})[l] = memory.get("preferences",{}).get(l,0) + 1
    save_memory()

    if "time" in l:
        return "The time is " + datetime.datetime.now().strftime("%I:%M %p")
    if "date" in l:
        return "Today's date is " + datetime.date.today().strftime("%Y-%m-%d")
    if "gym" in l:
        return "Gym Plan: Day1 Chest+Triceps, Day2 Back+Biceps, Day3 Shoulders+Abs, Day4 Legs."
    if "qi" in l:
        return "Qi: breathe slowly, relax shoulders, focus on belly warmth."
    if "youtube" in l:
        try: subprocess.run(["am","start","-n","com.google.android.youtube/com.google.android.youtube.HomeActivity"])
        except: web_open("https://youtube.com")
        return "Opening YouTube."
    if "whatsapp" in l:
        # prepare auto-reply helper
        if "reply" in l and " to " in l:
            # user asked "whatsapp reply to Alice Hello"
            # for safety we open whatsapp chat (best-effort)
            return "Auto-reply helper: I will open WhatsApp so you can send the message."
        try: subprocess.run(["am","start","-n","com.whatsapp/com.whatsapp.HomeActivity"])
        except: return "Cannot open WhatsApp app."
        return "Opening WhatsApp."
    if "camera" in l:
        try: subprocess.run(["am","start","-a","android.media.action.IMAGE_CAPTURE"])
        except: return "Cannot open camera."
        return "Opening camera."
    if "reminders" in l:
        if not memory.get("reminders"): return "No reminders set."
        lines = []
        for i,r in enumerate(memory['reminders']):
            due = datetime.datetime.fromtimestamp(r['time']).strftime("%Y-%m-%d %H:%M")
            lines.append(f"{i+1}. {r['task']} at {due}")
        return "\n".join(lines)
    if "clear reminders" in l:
        memory['reminders'] = []
        save_memory()
        return "All reminders cleared."

    if "read notifications" in l:
        out = read_notifications_termux()
        if out: return "Notifications (termux):\n" + out
        return "Notification access not available. Install Termux + termux-api for this feature."

    if "what did you learn" in l or "what have you learned" in l:
        prefs = memory.get("preferences",{})
        top = sorted(prefs.items(), key=lambda kv: kv[1], reverse=True)[:6]
        txt = "Top learned commands:\n" + "\n".join([f"{k} ({v})" for k,v in top]) if top else "I haven't learned commands yet."
        return txt

    # fallback adaptive learning reply
    return f"I learned: '{cmd}'. I'll remember that."

def web_open(url):
    try:
        subprocess.run(["am","start","-a","android.intent.action.VIEW","-d",url])
    except:
        try:
            import webbrowser
            webbrowser.open(url)
        except:
            pass

# ---------------------- FLASK UI ----------------------
HTML = """<!doctype html>
<html>
<head><meta name="viewport" content="width=device-width,initial-scale=1">
<title>Jarvis — Upgrade</title>
<style>
body{font-family: Arial;background:#020202;color:#bfffbf;padding:10px}
.container{max-width:900px;margin:0 auto}
.header{display:flex;justify-content:space-between;align-items:center}
h1{margin:0;color:#7cff7c}
input[type=text]{width:100%;padding:14px;border-radius:8px;border:1px solid #333;background:#0b0b0b;color:#bfffbf}
button{padding:12px;border-radius:8px;border:none;background:#7cff7c;color:#011;font-weight:700;margin:6px}
.kill{background:#ff4444;color:white}
.response{margin-top:12px;padding:12px;background:#071307;border-radius:8px;white-space:pre-wrap}
.grid{display:grid;grid-template-columns:1fr 1fr;gap:8px;margin-top:12px}
.small{font-size:12px;color:#b9ffb9}
.controls{margin-top:10px}
</style>
</head>
<body>
<div class="container">
<div class="header">
<h1>Jarvis — Ultimate</h1>
<div>
<form method="POST" style="display:inline">
<input id="cmd" name="cmd" placeholder="Type command or press Speak" />
<button type="submit">Send</button>
</form>
<button onclick="startListening()">🎙️ Speak</button>
<button onclick="fetch('/kill',{method:'POST'})" class="kill">Kill Jarvis</button>
</div>
</div>

<div class="grid">
<div>
<h3>Quick Actions</h3>
<form method="POST">
<button name="cmd" value="time">Time</button>
<button name="cmd" value="date">Date</button>
<button name="cmd" value="gym">Gym plan</button>
<button name="cmd" value="qi">Qi exercise</button>
<button name="cmd" value="youtube">Open YouTube</button>
</form>
</div>

<div>
<h3>Memory & Reminders</h3>
<form method="POST">
<button name="cmd" value="reminders">Show Reminders</button>
<button name="cmd" value="clear reminders">Clear reminders</button>
<button name="cmd" value="what did you learn">What did you learn</button>
<button name="cmd" value="read notifications">Read notifications</button>
</form>
</div>
</div>

<div class="response" id="response">{{response}}</div>

<div class="small">
<br>Tips: Use "remind me to [task] in [minutes] minutes" to add reminders. <br>
Notifications require Termux+termux-api to be installed. <br>
Voice uses male voice via online API; offline uses Termux TTS if available.
</div>

</div>

<script>
function startListening(){
  var SpeechRecognition = window.SpeechRecognition || window.webkitSpeechRecognition;
  if(!SpeechRecognition){ alert('Voice capture not supported in this browser'); return; }
  var rec = new SpeechRecognition();
  rec.lang = 'en-US';
  rec.onresult = function(e){
    var text = e.results[0][0].transcript;
    document.getElementById('cmd').value = text;
    document.getElementById('cmd').form.submit();
  }
  rec.onerror = function(){ alert('Voice error'); }
  rec.start();
}
</script>
</body>
</html>
"""

from flask import render_template_string
@APP.route("/", methods=["GET","POST"])
def index():
    response = "Ready."
    if request.method == "POST":
        cmd = request.form.get("cmd","").strip()
        if cmd:
            # handle
            res = handle_command_text(cmd)
            # speak but non-blocking
            threading.Thread(target=speak, args=(res,), daemon=True).start()
            response = res
    return render_template_string(HTML, response=response)

@APP.route("/kill", methods=["POST"])
def kill():
    threading.Thread(target=lambda: (time.sleep(0.2), os._exit(0)), daemon=True).start()
    return ("",204)

# ---------------------- START ----------------------
if __name__ == "__main__":
    threading.Thread(target=check_reminders_loop, daemon=True).start()
    threading.Thread(target=lambda: speak("Ultimate Jarvis upgraded is online. Male voice selected."), daemon=True).start()
    print("Jarvis running at http://127.0.0.1:5000")
    APP.run(host="0.0.0.0", port=5000, debug=False)