import requests, json, csv, os, sys, time, threading, webbrowser
from datetime import datetime
from http.server import HTTPServer, BaseHTTPRequestHandler
from urllib.parse import urlparse, parse_qs, quote

CLIENT_ID="3345668e0bf1ef099b1aa0de6689109e"
CLIENT_SECRET="cfa0606ac3823f656b1952e52dc162ca"
REDIRECT_URI="http://127.0.0.1:8080/callback"
BASE_URL="https://www.lfconnect.com/web"
FROM_DATE="01/01/2015"
TO_DATE=datetime.now().strftime("%m/%d/%Y")
TIMEZONE="GMT-7:00"
OUTPUT_DIR=r"C:\Users\Owner\Documents\lifefitness_data"
TOKEN_FILE=os.path.join(OUTPUT_DIR,".token_cache.json")
captured_code=None
server_error=None

class CallbackHandler(BaseHTTPRequestHandler):
    def do_GET(self):
        global captured_code,server_error
        qs=parse_qs(urlparse(self.path).query)
        if "code" in qs:
            captured_code=qs["code"][0]
            self.send_response(200);self.send_header("Content-Type","text/html");self.end_headers()
            self.wfile.write(b"<html><body><h2>Authorization successful! Close this tab.</h2></body></html>")
        elif "error" in qs:
            server_error=qs.get("error_description",qs.get("error",["Unknown"]))[0]
            self.send_response(200);self.send_header("Content-Type","text/html");self.end_headers()
            self.wfile.write(f"<html><body><h2>Error: {server_error}</h2></body></html>".encode())
        else:
            self.send_response(200);self.end_headers()
    def log_message(self,format,*args):pass

def start_server():
    s=HTTPServer(("127.0.0.1",8080),CallbackHandler)
    threading.Thread(target=s.serve_forever,daemon=True).start()
    print("  Callback server ready");return s

def load_token():
    try:
        if os.path.exists(TOKEN_FILE):
            with open(TOKEN_FILE) as f:t=json.load(f)
            if t.get("expires_at",0)>time.time()+60:print("  Using cached token");return t
    except:pass
    return None

def save_token(t):
    t["expires_at"]=time.time()+int(t.get("expires_in",3600))
    os.makedirs(OUTPUT_DIR,exist_ok=True)
    with open(TOKEN_FILE,"w") as f:json.dump(t,f,indent=2)

def refresh_token(rt):
    r=requests.post(f"{BASE_URL}/refreshaccess",params={"grant_type":"refresh_token","client_id":CLIENT_ID,"client_secret":CLIENT_SECRET,"refresh_token":rt})
    r.raise_for_status();t=r.json();save_token(t);return t

def browser_auth():
    global captured_code,server_error
    captured_code=server_error=None
    s=start_server()
    url=f"{BASE_URL}/oauthAuthorize?response_type=code&client_id={CLIENT_ID}&redirect_uri={quote(REDIRECT_URI,safe='')}"
    print("  Opening browser - login as: darekeasterly@gmail.com")
    webbrowser.open(url)
    for _ in range(240):
        if captured_code or server_error:break
        time.sleep(0.5)
    s.shutdown()
    if server_error:print(f"Denied: {server_error}");sys.exit(1)
    if not captured_code:print("Timed out");sys.exit(1)
    r=requests.post(f"{BASE_URL}/authorizeresponse",params={"grant_type":"authorization_code","client_id":CLIENT_ID,"client_secret":CLIENT_SECRET,"code":captured_code})
    r.raise_for_status();t=r.json()
    if "access_token" not in t:print(f"Bad response: {t}");sys.exit(1)
    save_token(t);print(f"  Token obtained");return t

def get_token():
    c=load_token()
    if c:
        if c.get("expires_at",0)<=time.time()+60:
            if c.get("refresh_token"):
                try:return refresh_token(c["refresh_token"])
                except Exception as e:print(f"  Refresh failed: {e}")
        else:return c
    return browser_auth()

def api_get(path,token,params=None):
    p={"access_token":token};p.update(params or {})
    try:
        r=requests.get(f"{BASE_URL}/api2{path}",params=p,headers={"Accept":"application/json"},timeout=30)
        if r.status_code==200:
            try:return r.json()
            except:return r.text
        else:print(f"  {path} HTTP {r.status_code}: {r.text[:200]}");return None
    except Exception as e:print(f"  {path} error: {e}");return None

def save_json(data,fn):
    os.makedirs(OUTPUT_DIR,exist_ok=True)
    p=os.path.join(OUTPUT_DIR,fn)
    with open(p,"w",encoding="utf-8") as f:json.dump(data,f,indent=2)
    print(f"  Saved {fn} ({os.path.getsize(p):,} bytes)")

def flatten(d,pk="",sep="_"):
    items=[]
    for k,v in d.items():
        nk=f"{pk}{sep}{k}" if pk else k
        if isinstance(v,dict):items.extend(flatten(v,nk,sep).items())
        elif isinstance(v,list):items.append((nk,json.dumps(v)))
        else:items.append((nk,v))
    return dict(items)

def save_csv(records,fn):
    if not records:print(f"  No data for {fn}");return
    os.makedirs(OUTPUT_DIR,exist_ok=True)
    p=os.path.join(OUTPUT_DIR,fn)
    flat=[flatten(r) if isinstance(r,dict) else {"value":r} for r in records]
    fields=sorted({k for row in flat for k in row.keys()})
    with open(p,"w",newline="",encoding="utf-8") as f:
        w=csv.DictWriter(f,fieldnames=fields,extrasaction="ignore")
        w.writeheader();w.writerows(flat)
    print(f"  Saved {fn} ({os.path.getsize(p):,} bytes)")

def extract(data,keys):
    if isinstance(data,list):return data
    if isinstance(data,dict):
        for k in keys:
            if k in data:v=data[k];return v if isinstance(v,list) else [v]
        vals=list(data.values())
        if len(vals)==1:return vals[0] if isinstance(vals[0],list) else [vals[0]]
    return [data] if data else []

def main():
    print("\n"+"="*60+"\n  Life Fitness Workout Data Exporter")
    print(f"  {FROM_DATE} to {TO_DATE}\n"+"="*60)
    t=get_token();tok=t["access_token"]
    print("\n[DATA] Downloading...\n")
    dp={"fromDate":FROM_DATE,"toDate":TO_DATE,"timezone":TIMEZONE}
    all_data={}
    eps=[
        ("User profile","/user",None,"user",["user"],"user_profile"),
        ("LF equipment","/workoutresults/get_lifefitness_results",dp,"lf_workouts",["resultProgressLifefitnessWorkoutData","lifefitnessList","workouts"],"lifefitness_workouts"),
        ("Manual cardio","/workoutresults/get_manualcardio_results",dp,"manual_cardio",["resultProgressManualCardioWorkoutData","manualCardioList","workouts"],"manual_cardio_workouts"),
        ("Manual strength","/workoutresults/get_manualstrength_results",dp,"manual_strength",["resultProgressManualStrengthWorkoutData","manualStrengthList"],"manual_strength_workouts"),
        ("GPS workouts","/workoutresults/get_gps_results",dp,"gps_workouts",["resultProgressGPSWorkoutData","gpsList","workouts"],"gps_workouts"),
        ("Daily progress","/workoutresults/get_results_daily",dp,"daily_progress",["resultProgressDailyData","dailyList","days"],"daily_progress"),
        ("Workout progress","/workoutresults/get_results_workout",dp,"workout_progress",["resultProgressWorkoutData","workoutList","workouts"],"workout_progress"),
    ]
    n=len(eps)+1
    for i,(label,path,params,key,lkeys,base) in enumerate(eps,1):
        print(f"[{i}/{n}] {label}")
        data=api_get(path,tok,params)
        if data:
            all_data[key]=data;recs=extract(data,lkeys)
            save_json(data,f"{base}.json");save_csv(recs,f"{base}.csv")
        else:print("  No data")
        print()
    print(f"[{n}/{n}] Summary")
    s=api_get("/workoutresults/get_summary_results",tok,{"currDate":TO_DATE,"unit":"I","timezone":TIMEZONE})
    if s:
        all_data["summary"]=s;save_json(s,"summary.json")
        save_csv([s] if isinstance(s,dict) else s,"summary.csv")
    save_json(all_data,"ALL_workout_data.json")
    print(f"\n{'='*60}\n  Done! Saved to: {OUTPUT_DIR}\n{'='*60}\n")

if __name__=="__main__":main()
