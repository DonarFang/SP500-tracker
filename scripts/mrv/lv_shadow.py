"""Paired observation only; no network price lookup or live signal writes."""
import datetime as dt, calendar, hashlib, json, math, os, re, statistics, subprocess, sys
from pathlib import Path
from zoneinfo import ZoneInfo
import j4_model as j4
from vendor import live_calendar as lc
BUNDLE={"2026":{"cal_end":"2025-12-31","cal_from":2023,"cal_n":421,"heads":{"J2":{"alpha":-2.4310449025247007,"beta":[0.4966122712852421,0.1649060464983708,-0.022007288618963235,-0.06305957079396993,0.0018284458593479521,-0.05013604718183205,0.031841940538139775,-0.22486298306984173,-0.12645982829178123,-0.07766151912878635,0.05009321490927883,0.08102250070918535,0.05487166466006474,-0.07011975047642596,-0.009305237119026241],"cols":["lv","lnon","lsev","S1sign","S1pct","S2sign","S2pct","S2U","S2D","V1sign","V1pct","V2sign","V2pct","V2U","V2D"],"cut":-1.2126492382687435,"hi":[2.9902924886955655,-0.908173649424381,-2.734219835739812,1.0,1.7037236976361538,1.0,2.6475033294586527,1.0,1.0,1.0,21.017322609384774,1.0,26.046877220644646,1.0,1.0],"lo":[2.269028309465203,-3.2245470404439063,-5.722400415583985,-1.0,-1.6699036208782447,-1.0,-2.0422227950539593,0.0,0.0,-1.0,-14.948668054857475,-1.0,-22.824807369005324,0.0,0.0],"mu":[2.681196934025971,-2.2552072246653974,-4.676025714301892,0.13938315539739027,0.10203349863641431,0.14887307236061684,0.2167764913295239,0.3107947805456702,0.16666666666666666,-0.07058125741399762,0.02880071025780819,-0.12277580071174377,-0.32302491397787086,0.19098457888493475,0.2888493475682088],"scale":[0.18173605636732348,0.5819830869574849,0.7059015652822597,0.9899389961918154,0.622206461232472,0.9885563658768776,0.8816732453682226,0.46281895480980306,0.37267799624996106,0.9960184170239239,6.32332969868757,0.9897413927222319,8.71343827768238,0.39307692569403596,0.45322775949584776],"sd":0.614480494510702},"TS":{"alpha":-2.417704039322729,"beta":[0.5056234216868298,0.18283688228469405,-0.03230513583717215,-0.2419285634864476],"cols":["lv","lnon","lsev","Ssame"],"cut":-1.2240054772513935,"hi":[2.9902924886955655,-0.908173649424381,-2.734219835739812,1.0],"lo":[2.269028309465203,-3.2245470404439063,-5.722400415583985,0.0],"mu":[2.681196934025971,-2.2552072246653974,-4.676025714301892,0.4774614472123369],"scale":[0.18173605636732348,0.5819830869574849,0.7059015652822597,0.4994917553255938],"sd":0.5764613360647792},"TV":{"alpha":-2.4006244810854676,"beta":[0.49712788287268733,0.1957521123031922,-0.04548281469641442,-0.12735357832803845],"cols":["lv","lnon","lsev","Vsame"],"cut":-1.3374777395473783,"hi":[2.9902924886955655,-0.908173649424381,-2.734219835739812,1.0],"lo":[2.269028309465203,-3.2245470404439063,-5.722400415583985,0.0],"mu":[2.681196934025971,-2.2552072246653974,-4.676025714301892,0.47983392645314354],"scale":[0.18173605636732348,0.5819830869574849,0.7059015652822597,0.49959316396213926],"sd":0.5105008151605587}},"med5_cut":0.0,"train_end":2022},"2027":{"cal_end":"2026-10-16","cal_from":2024,"cal_n":395,"heads":{"J2":{"alpha":-2.3914473944871806,"beta":[0.4897148210098433,0.17916621222007262,-0.04063596400365221,-0.04395281509869249,0.03971333012427021,-0.061105725702950225,0.03442485782362225,-0.23719633760153622,-0.15410206745460206,-0.04502891980757243,0.07249466102884405,0.0444230926293489,0.03810820619911163,-0.06420055184069448,-0.002601590584027668],"cols":["lv","lnon","lsev","S1sign","S1pct","S2sign","S2pct","S2U","S2D","V1sign","V1pct","V2sign","V2pct","V2U","V2D"],"cut":-1.2284906000694347,"hi":[2.990508623407329,-0.9060512564669883,-2.7775861758272216,1.0,1.705032160785022,1.0,2.6592194423462527,1.0,1.0,1.0,20.676958335606948,1.0,25.776007399078736,1.0,1.0],"lo":[2.274617495117085,-3.219316127661529,-5.722969940179705,-1.0,-1.6546250226829609,-1.0,-2.0230052488736296,0.0,0.0,-1.0,-14.582357751865052,-1.0,-22.407576827058524,0.0,0.0],"mu":[2.68766371201424,-2.238044994093367,-4.686314788444707,0.14215952251763428,0.10286133080586353,0.149755832881172,0.22087425248916526,0.31036353771025504,0.16440586001085186,-0.07433532284319046,0.029420110689895206,-0.13402061855670103,-0.34743792526375616,0.18773738469886056,0.2935431361909929],"scale":[0.180259056553698,0.5815516927348053,0.706514342725183,0.9895696420971003,0.6319294089773752,0.9884485808177577,0.8932198860440302,0.4626424236602478,0.3706434583328654,0.995599667634247,6.195262367448066,0.9882370858390738,8.537191358621959,0.3905023163635468,0.45538507154511926],"sd":0.5659312875421969},"TS":{"alpha":-2.3851600269430566,"beta":[0.4958598930627058,0.18847443704723182,-0.0445464112660795,-0.2603976080407403],"cols":["lv","lnon","lsev","Ssame"],"cut":-1.2363897245425726,"hi":[2.990508623407329,-0.9060512564669883,-2.7775861758272216,1.0],"lo":[2.274617495117085,-3.219316127661529,-5.722969940179705,0.0],"mu":[2.68766371201424,-2.238044994093367,-4.686314788444707,0.4747693977211069],"scale":[0.180259056553698,0.5815516927348053,0.706514342725183,0.4993630109535909],"sd":0.5404085047765579},"TV":{"alpha":-2.364231911847003,"beta":[0.49001086943937006,0.2064291927270727,-0.059419353792015184,-0.12087916507227463],"cols":["lv","lnon","lsev","Vsame"],"cut":-1.3305891745594187,"hi":[2.990508623407329,-0.9060512564669883,-2.7775861758272216,1.0],"lo":[2.274617495117085,-3.219316127661529,-5.722969940179705,0.0],"mu":[2.68766371201424,-2.238044994093367,-4.686314788444707,0.4812805208898535],"scale":[0.180259056553698,0.5815516927348053,0.706514342725183,0.4996494582223099],"sd":0.4835041530860057}},"med5_cut":-0.012597671565360062,"train_end":2023}}
ROOT=Path(__file__).resolve().parents[2]
NY=ZoneInfo('America/New_York')
UTC=dt.timezone.utc
DATE=dt.date.fromisoformat
DAY=dt.timedelta(days=1)
BASE='exports/mrv/j4'
LEVELS=['light','moderate','severe']
def digest(x):return hashlib.sha256(x).hexdigest()
def enc(x):return (json.dumps(x,ensure_ascii=False,indent=2,sort_keys=True,allow_nan=False)+'\n').encode()
def need(v,tag):
 if not v:raise ValueError(tag)
def at(day,h,m=0):return dt.datetime.combine(day,dt.time(h,m),NY)
def score(w,n,s,yr):
 b=BUNDLE[str(yr)]
 def lg(x):
  x=min(1-1e-6,max(1e-6,x))
  return math.log(x/(1-x))
 f=dict(lv=math.log(w[-1][3]),lnon=lg(n),lsev=lg(s))
 for k,j in [('S',2),('V',3)]:
  x,y,z=[a[j] for a in w[-3:]]
  f[k+'same']=int(x<y<z or x>y>z)
  f[k+'2U']=int(x<y<z);f[k+'2D']=int(x>y>z)
  f[k+'1sign']=int(z>y)-int(z<y);f[k+'2sign']=int(y>x)-int(y<x)
  f[k+'1pct']=100*(z/y-1);f[k+'2pct']=100*(z/x-1)
 zs={}
 for key,h in b['heads'].items():
  val=h['alpha']
  for i,col in enumerate(h['cols']):
   r=max(h['lo'][i],min(h['hi'][i],f[col]))
   val+=(r-h['mu'][i])/h['scale'][i]*h['beta'][i]
  zs[key]=(val-h['cut'])/h['sd']
 med=statistics.median(zs.values())
 return dict(z=zs,median=med,cut=b['med5_cut'],M2of3=sum(v>0 for v in zs.values())>=2,Med5=med>b['med5_cut'])
def forecast(root,cal,t,day,now,sha,clock):
 target=str(day);p=json.loads((root/BASE/'predictions'/(target+'.json')).read_bytes())
 pid=p['prediction_id']
 need(re.fullmatch('[a-f0-9]{64}',pid) and p['model']=='J4_joint' and p['bundle_id']==j4.HASH,'J4_ID')
 need(p['feature_date']==str(t) and p['target_date']==target,'SOURCE_DATE')
 born=dt.datetime.fromisoformat(p['generated_utc'])
 need(p['evidence_class']=='BEFORE_TARGET_OPEN' and at(t,18)<=born<=now<at(day,9,25),'PREOPEN_REQUIRED')
 path='data/mrv/j4-snapshots/'+pid+'/input-window.json'
 raw=(root/path).read_bytes() if (root/path).is_file() else subprocess.check_output(['git','show',sha+':'+path],cwd=root)
 snap=json.loads(raw);w=snap['rows'];ds=[];cur=t
 while len(ds)<26:
  if cal.is_session(cur):ds.append(str(cur))
  cur-=DAY
 need(snap['columns']==['high','low','close','vix'] and snap['sessions']==p['source_sessions']==ds[::-1] and len(w)==26 and w[-1][2]==p['previous_close'] and digest(enc(w))==p['input_hash'],'SNAPSHOT')
 b=j4.bundle(root)
 n,s,g=j4.infer(b,j4.features(w,b))
 need(g==p['model_grade'] and abs(n-p['score_nonmild'])<1e-12 and abs(s-p['score_severe'])<1e-12,'J4_PARITY')
 need(isinstance(p['events'],list) and p['final_grade']==('severe' if p['events'] else g),'OVERLAY')
 local=p['calendar_health']['LOCAL']
 healthy=(local.get('calendar_mode')=='LOCAL_VERIFIED' and not any(local.get(k) for k in ('review_overdue','pending_changes','review_error')) and local['coverage_start']<=target<=local['coverage_end'])
 scores=score(w,n,s,day.year)
 reason='EVENT' if p['events'] else 'HIGH_VIX' if w[-1][3]>20 else 'CALENDAR_HOLD' if not healthy else 'PAIR'
 raw={'J4':g}
 for k in ['M2of3','Med5']:
  raw[k]='moderate' if g=='light' and w[-1][3]<=20 and scores[k] else g
 captured=clock()
 need(now<=captured<at(day,9,25),'CUTOFF')
 return dict(target=target,asof=str(t),source_commit=sha,source_id=pid,input_hash=p['input_hash'],source_utc=p['generated_utc'],saved_utc=captured.isoformat(),
   events=p['events'],calendar_ok=healthy,vix=w[-1][3],prev_close=w[-1][2],source_grade=g,source_final=p['final_grade'],scores=scores,grades=raw,
   final={k:('severe' if p['events'] else v) for k,v in raw.items()},scope=reason,parameter_year=day.year)
def six(start):
 mon=start.month+6;y=start.year+int(mon>12);mon=(mon-1)%12+1
 return dt.date(y,mon,min(start.day,calendar.monthrange(y,mon)[1]))
def outcome(root,rec,now):
 day=DATE(rec['target']);path=root/BASE/'actuals'/(str(day)+'.json')
 if not path.exists() or now<at(day,18):return None
 a=json.loads(path.read_bytes())
 loss,label=j4.label(rec['prev_close'],a['target_low'])
 need(a['date']==str(day) and a['prediction_id']==rec['source_id'] and a['previous_close']==rec['prev_close'] and a['class']==label and abs(loss-a['loss'])<1e-12 and at(day,18)<=dt.datetime.fromisoformat(a['recorded_utc'])<=now,'OUTCOME:'+str(day))
 return dict(label=label,low=a['target_low'],loss=loss,recorded_utc=a['recorded_utc'])
def summarize(log,cal,now):
 start=DATE(log['start']);end=six(start);d=start;missing=[];pending=[];pairs=[];totals={}
 while d<end and now>=at(d,9,25):
  if cal.is_session(d):
   key=str(d);r=log['forecasts'].get(key);a=log['actuals'].get(key)
   if not r:missing.append(key)
   else:
    tag=r['scope'];totals[tag]=totals.get(tag,0)+1
    if not a:pending.append(key)
    elif tag=='PAIR':pairs.append((r['grades'],a['label']))
  d+=DAY
 def pct(n,m):return '—' if not m else f'{100*n/m:.2f}%'
 lines=['# J4-LV · 影子验证（仅研究）','',f'固定半年：{start} 至 {end-DAY}（含，ET） · 已过留存截止的交易日 {sum(totals.values())+len(missing)} · 可配对且已结算 {len(pairs)}','',
  '仅前收 VIX≤20、排除事件及下一交易日、日历正常。按同一前收至目标日最低价判定。','',
  '| 模型 | 轻度精确率 | 轻度认出率 | 中度报轻 | 严重报轻 | 真轻错升 | 中度比J4多识别 / 丢失 |',
  '|---|---:|---:|---:|---:|---:|---:|']
 for model in ('J4','M2of3','Med5'):
  cm=[[sum(y==i and g[model]==j for g,y in pairs) for j in LEVELS] for i in LEVELS]
  hit=cm[0][0];pr=sum(row[0] for row in cm);li=sum(cm[0])
  gain=sum(y=='moderate' and g[model]=='moderate' and g['J4']!='moderate' for g,y in pairs)
  drop=sum(y=='moderate' and g[model]!='moderate' and g['J4']=='moderate' for g,y in pairs)
  lines.append(f'|{model}|{hit}/{pr} {pct(hit,pr)}|{hit}/{li} {pct(hit,li)}|{cm[1][0]}/{sum(cm[1])}|{cm[2][0]}/{sum(cm[2])}|{li-hit}|{gain} / {drop}|')
 diff=[r['target'] for r in log['forecasts'].values() if DATE(r['target'])<end and r['scope']=='PAIR' and r['grades']['M2of3']!=r['grades']['Med5'] and r['target'] in log['actuals']]
 lines+=['',f'两项 LV 已结算分歧：{len(diff)} 天。'+', '.join(sorted(diff)),'','缺失日期：'+(', '.join(missing) or '无'),'','待结算：'+(', '.join(pending) or '无'),'',f'事件窗口排除 {totals.get("EVENT",0)}，高 VIX 排除 {totals.get("HIGH_VIX",0)}，日历待核 {totals.get("CALENDAR_HOLD",0)}。','',
  '2026 两个 LV 门槛等价；2027 为截至 2026-10-16 的预冻结版本。半年为复核节点；样本少、缺失或无分歧时不自动判优。']
 if now>=at(end,0):lines+=['','半年期已结束，核对缺失及待结算后再作评审。']
 return '\n'.join(lines)+'\n'
def update(root,folder,sha,clock):
 now=clock()
 cal=lc.load_live_trading_calendar(root/'config/live_calendar/us_equity_calendar_v1.0.json')
 t=now.astimezone(NY).date()
 while not cal.is_session(t) or now<at(t,18):t-=DAY
 day=cal.next_session(t)
 path=folder/'journal.json';finger=digest(enc(BUNDLE))
 log=json.loads(path.read_bytes()) if path.exists() else None
 if not log:
  need(log is None,'EMPTY_LOG')
  if now>=at(day,9,25):
   print('WAIT_NEXT_PREOPEN');return
  log=dict(schema=1,parameters=finger,start=str(day),forecasts={},actuals={})
 need(log['schema']==1 and log['parameters']==finger,'FROZEN_PARAMETER_CONFLICT')
 errors=[]
 if now<at(day,9,25) and str(day) not in log['forecasts']:
  try:
   r=forecast(root,cal,t,day,now,sha,clock)
   log['forecasts'][str(day)]=r
   print('SHADOW_SAVED',day,r['scope'])
  except Exception as err:errors.append(str(err))
 for k,r in log['forecasts'].items():
  if k in log['actuals']:continue
  try:
   a=outcome(root,r,now)
   if a:log['actuals'][k]=a
   elif now>=at(DATE(k)+DAY,18):errors.append('PENDING_ACTUAL:'+k)
  except Exception as err:errors.append(str(err))
 report=summarize(log,cal,now)
 path.write_bytes(enc(log));(folder/'README.md').write_text(report,encoding='utf8')
 if os.getenv('GITHUB_STEP_SUMMARY'):
  with open(os.environ['GITHUB_STEP_SUMMARY'],'a',encoding='utf8') as fp:fp.write(report)
 print('TOTAL',len(log['forecasts']),'ACTUALS',len(log['actuals']))
 if errors:raise ValueError(' / '.join(errors[:4]))
if __name__=='__main__':
 update(ROOT,Path(sys.argv[1]),subprocess.check_output(['git','rev-parse','HEAD'],text=True).strip(),lambda:dt.datetime.now(UTC))
