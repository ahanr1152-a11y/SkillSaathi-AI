import os, json, base64, sqlite3
from datetime import datetime, timedelta
from pathlib import Path
from typing import Optional
import httpx
from dotenv import load_dotenv
from fastapi import FastAPI, HTTPException, UploadFile, File
from fastapi.middleware.cors import CORSMiddleware
from pydantic import BaseModel, Field

ROOT = Path(__file__).resolve().parents[1]
load_dotenv(ROOT / "backend" / ".env")
DB = ROOT / "database" / "skillsaathi.db"
DB.parent.mkdir(exist_ok=True)
app = FastAPI(title="SkillSaathi AI")
origins=[x.strip() for x in os.getenv("FRONTEND_ORIGINS","http://localhost:5173").split(",") if x.strip()]
frontend_host=os.getenv("FRONTEND_ORIGIN_HOST","").strip()
app.add_middleware(CORSMiddleware, allow_origins=origins, allow_origin_regex=(rf"https://{__import__('re').escape(frontend_host)}" if frontend_host else None), allow_methods=["*"], allow_headers=["*"])

def conn():
    c=sqlite3.connect(DB); c.row_factory=sqlite3.Row; return c
with conn() as c:
    c.executescript('''CREATE TABLE IF NOT EXISTS sessions(id INTEGER PRIMARY KEY, skill TEXT, language TEXT, difficulty TEXT, mode TEXT, score INTEGER, created_at TEXT);
    CREATE TABLE IF NOT EXISTS answers(id INTEGER PRIMARY KEY, session_id INTEGER, question TEXT, answer TEXT, assessment TEXT, FOREIGN KEY(session_id) REFERENCES sessions(id));
    CREATE TABLE IF NOT EXISTS roadmaps(id INTEGER PRIMARY KEY, session_id INTEGER, day INTEGER, topic TEXT, objective TEXT, activity TEXT, duration INTEGER, outcome TEXT, done INTEGER DEFAULT 0);
    CREATE TABLE IF NOT EXISTS preferences(id INTEGER PRIMARY KEY CHECK(id=1), language TEXT DEFAULT 'English', difficulty TEXT DEFAULT 'Beginner', mode TEXT DEFAULT 'Voice practice');
    INSERT OR IGNORE INTO preferences(id) VALUES(1);''')

class Start(BaseModel): skill:str; language:str="English"; difficulty:str="Beginner"; mode:str="Voice practice"; project_name:Optional[str]=None; project_description:Optional[str]=None; audience:Optional[str]=None
class Submit(BaseModel): session_id:int; question:str; answer:str; turn:int=1

def api_key():
    key=os.getenv("SARVAM_API_KEY", "").strip()
    if not key: raise HTTPException(503,"Sarvam API key is not configured. Add SARVAM_API_KEY to backend/.env and restart the server.")
    return key

async def chat(messages, temperature=.4):
    key=api_key()
    async with httpx.AsyncClient(timeout=60) as client:
        r=await client.post("https://api.sarvam.ai/v1/chat/completions", headers={"api-subscription-key":key,"Content-Type":"application/json"}, json={"model":"sarvam-105b-conversations","messages":messages,"temperature":temperature})
    if r.status_code==401: raise HTTPException(401,"Sarvam rejected the API key. Check backend/.env.")
    if r.status_code==429: raise HTTPException(429,"Sarvam rate limit reached. Please try again shortly.")
    if r.status_code>=400: raise HTTPException(r.status_code,"Sarvam request failed: "+r.text[:300])
    try: return r.json()["choices"][0]["message"]["content"]
    except Exception: raise HTTPException(502,"Sarvam returned an unexpected chat response.")

def parse_json(text):
    try: return json.loads(text)
    except Exception:
        try: return json.loads(text[text.index("{"):text.rindex("}")+1])
        except Exception: raise HTTPException(502,"AI response was not valid structured JSON. Please retry.")

@app.get("/api/health")
def health(): return {"ok":True,"sarvam_configured":bool(os.getenv("SARVAM_API_KEY"))}

@app.post("/api/session/start")
async def start(s:Start):
    prompt=f"Create one useful first practice question for skill: {s.skill}; language: {s.language}; difficulty: {s.difficulty}; mode: {s.mode}. For pitch practice context: {s.project_name or ''} {s.project_description or ''} audience {s.audience or ''}. Return only the question, no preamble."
    q=await chat([{"role":"user","content":prompt}])
    with conn() as c:
        cur=c.execute("INSERT INTO sessions(skill,language,difficulty,mode,created_at) VALUES(?,?,?,?,?)",(s.skill,s.language,s.difficulty,s.mode,datetime.utcnow().isoformat()))
        sid=cur.lastrowid
    return {"session_id":sid,"question":q.strip()}

@app.post("/api/session/answer")
async def answer(a:Submit):
    with conn() as c:
        row=c.execute("SELECT * FROM sessions WHERE id=?",(a.session_id,)).fetchone()
    if not row: raise HTTPException(404,"Session not found")
    with conn() as c:
        history=[dict(x) for x in c.execute("SELECT question,answer,assessment FROM answers WHERE session_id=? ORDER BY id",(a.session_id,))]
    system='''You are SkillSaathi, a rigorous but kind skills coach. Assess the answer fairly and adapt the next question: score below 50 simplify and explain the concept; 50-79 keep level and ask a follow-up; 80+ increase difficulty. Never claim to measure pronunciation, emotion, or confidence from text. Return ONLY JSON with keys score (integer 0-100), criteria (object with relevance, clarity, correctness, completeness, communication integer scores 0-100), strengths (array), weaknesses (array), mistakes (array), suggestions (array), improved_answer (string), recommended_next_practice (string), next_question (string), next_difficulty (Beginner/Intermediate/Advanced), concept_explanation (string).'''
    context="\n".join(f"Earlier Q: {h['question']}\nEarlier answer: {h['answer']}" for h in history)
    prompt=f"Skill: {row['skill']}\nLanguage: {row['language']}\nCurrent difficulty: {row['difficulty']}\nEarlier session context:\n{context or 'This is the first answer.'}\nCurrent question: {a.question}\nCurrent answer: {a.answer}\nTurn {a.turn} of 5. Evaluate the current answer against the criteria and do not repeat earlier questions. For pitch practice assess problem clarity, solution clarity, innovation, feasibility and structure within criteria."
    result=parse_json(await chat([{"role":"system","content":system},{"role":"user","content":prompt}]))
    for k in ["score","criteria","strengths","weaknesses","mistakes","suggestions","improved_answer","recommended_next_practice","next_question","next_difficulty"]:
        if k not in result: raise HTTPException(502,"AI assessment is missing required fields. Please retry.")
    if not isinstance(result["score"],int) or not 0<=result["score"]<=100: raise HTTPException(502,"AI assessment score was invalid.")
    with conn() as c: c.execute("INSERT INTO answers(session_id,question,answer,assessment) VALUES(?,?,?,?)",(a.session_id,a.question,a.answer,json.dumps(result,ensure_ascii=False)))
    return result

@app.post("/api/speech/transcribe")
async def transcribe(audio:UploadFile=File(...),language:str="en-IN"):
    key=api_key(); data=await audio.read()
    if len(data)>20*1024*1024: raise HTTPException(413,"Audio file is too large.")
    if not data: raise HTTPException(400,"Audio recording is empty.")
    async with httpx.AsyncClient(timeout=60) as client:
        r=await client.post("https://api.sarvam.ai/speech-to-text",headers={"api-subscription-key":key},data={"model":"saaras:v4","language_code":language,"mode":"transcribe"},files={"file":(audio.filename or "answer.webm",data,audio.content_type or "audio/webm")})
    if r.status_code>=400: raise HTTPException(r.status_code,"Speech transcription failed: "+r.text[:250])
    try:return {"transcript":r.json()["transcript"]}
    except Exception:raise HTTPException(502,"Sarvam returned no transcript.")

@app.post("/api/speech/speak")
async def speak(body:dict):
    key=api_key(); text=body.get("text","")[:2500]; language=body.get("language_code","en-IN")
    async with httpx.AsyncClient(timeout=60) as client:
        r=await client.post("https://api.sarvam.ai/text-to-speech",headers={"api-subscription-key":key,"Content-Type":"application/json"},json={"text":text,"model":"bulbul:v4-flash","language_code":language,"speaker":"shalini_enhi_companion"})
    if r.status_code>=400: raise HTTPException(r.status_code,"Speech generation failed: "+r.text[:250])
    try:return {"audio":r.json()["audios"][0],"content_type":"audio/wav"}
    except Exception:raise HTTPException(502,"Sarvam returned no audio.")

@app.post("/api/session/{sid}/finish")
async def finish(sid:int):
    with conn() as c:
        rows=c.execute("SELECT assessment FROM answers WHERE session_id=? ORDER BY id",(sid,)).fetchall()
        if not rows: raise HTTPException(400,"No answers to finish.")
        scores=[json.loads(x[0])["score"] for x in rows]; c.execute("UPDATE sessions SET score=? WHERE id=?",(round(sum(scores)/len(scores)),sid))
        weak=[]
        for x in rows: weak+=json.loads(x[0]).get("weaknesses",[])
    plan=parse_json(await chat([{"role":"user","content":f"Create a practical personalized 7 day skill learning roadmap based on these real assessment weaknesses: {weak}. Return only JSON object {{roadmap:[{{day:1,topic,objective,activity,duration,outcome}}, ...]}}. Use 7 days."}]))
    with conn() as c:
        for d in plan.get("roadmap",[]): c.execute("INSERT INTO roadmaps(session_id,day,topic,objective,activity,duration,outcome) VALUES(?,?,?,?,?,?,?)",(sid,d["day"],d["topic"],d["objective"],d["activity"],int(d["duration"]),d["outcome"]))
    return {"score":round(sum(scores)/len(scores)),"roadmap":plan.get("roadmap",[])}

@app.get("/api/dashboard")
def dashboard():
    with conn() as c:
        sessions=[dict(x) for x in c.execute("SELECT * FROM sessions WHERE score IS NOT NULL ORDER BY created_at DESC")]
        roadmap=[dict(x) for x in c.execute("SELECT * FROM roadmaps ORDER BY day")]
        answers=[json.loads(x[0]) for x in c.execute("SELECT assessment FROM answers")]
    return {"sessions":sessions,"roadmap":roadmap,"completed":len(sessions),"average_score":round(sum(x['score'] for x in sessions)/len(sessions)) if sessions else None,"assessments":answers}

@app.get("/api/preferences")
def get_preferences():
    with conn() as c: return dict(c.execute("SELECT language,difficulty,mode FROM preferences WHERE id=1").fetchone())

@app.put("/api/preferences")
def save_preferences(body:dict):
    if body.get("language") not in {"English","Hindi","Hinglish"} or body.get("difficulty") not in {"Beginner","Intermediate","Advanced"} or body.get("mode") not in {"Voice practice","Text practice","Mock interview"}:
        raise HTTPException(422,"Unsupported preference value")
    with conn() as c: c.execute("UPDATE preferences SET language=?,difficulty=?,mode=? WHERE id=1",(body["language"],body["difficulty"],body["mode"]))
    return body

@app.patch("/api/roadmap/{item_id}")
def roadmap_done(item_id:int,body:dict):
    with conn() as c:
        cur=c.execute("UPDATE roadmaps SET done=? WHERE id=?",(1 if body.get("done") else 0,item_id))
        if not cur.rowcount: raise HTTPException(404,"Roadmap item not found")
    return {"ok":True}
