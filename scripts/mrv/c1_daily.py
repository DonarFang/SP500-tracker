"""J4-LV-C1 v1.0. A separate, atomic ledger, reading the original J4 archives."""
import datetime as dt, json, hashlib, os, re, tempfile
from pathlib import Path
from zoneinfo import ZoneInfo
import j4_model as j4
from vendor.live_calendar import load_live_trading_calendar
UTC=dt.timezone.utc
NY=ZoneInfo('America/New_York')
ROOT=Path(__file__).resolve().parents[2]
START='2026-12-03'
MODEL='J4-LV-C1'
KEYS=('model bundle_id feature_date target_date previous_close source_sessions input_hash '
      'events score_nonmild score_severe model_grade final_grade thresholds probabilities probability_status').split()
def check(ok,msg):
    if not ok:raise ValueError(msg)
def sha(raw):return hashlib.sha256(raw).hexdigest()
def encoded(x):return (json.dumps(x,ensure_ascii=False,sort_keys=True,indent=2,allow_nan=False)+'\n').encode()
def read(f):return json.loads(f.read_bytes())
def atomic(f,x):
    f.parent.mkdir(parents=True,exist_ok=True)
    raw=encoded(x)
    if f.exists() and f.read_bytes()==raw:return
    with tempfile.NamedTemporaryFile(dir=f.parent,delete=False) as fp:
        fp.write(raw)
    os.replace(fp.name,f)
def healthy(p):
    z=p['calendar_health'].get('LOCAL',{})
    return (z.get('calendar_mode')=='LOCAL_VERIFIED' and z.get('coverage_start','~')<=p['target_date']<=z.get('coverage_end','')
            and not any(z.get(k) for k in ['review_overdue','pending_changes','review_error']))
def classify(prev,low,close):
    check(0<low<=close and prev>0,'invalid OHLC')
    a=j4.label(prev,low)[1];b=j4.label(prev,close)[1]
    return a,b,'severe' if a=='severe' else b
def build(root,now):
    cal=load_live_trading_calendar(root/'config/live_calendar/us_equity_calendar_v1.0.json')
    bundle=j4.bundle(root)
    src=root/'exports/mrv/j4'
    dest=root/'exports/mrv/c1/dashboard.json'
    status=read(src/'status.json');latest=read(src/'latest.json')
    check(status['status']=='READY' and latest['prediction_id']==status['prediction_id'] and latest['target_date']==status['target_date'],'upstream not current')
    index=read(src/'history.json')
    days=[x for x in index if x['target_date']>=START]
    dates=[x['target_date'] for x in days]
    check(dates==sorted(set(dates)) and dates[-1]==latest['target_date'],'bad history')
    old=read(dest) if dest.exists() else None
    if old:check(old['version']==VERSION and old['model']==MODEL,'ledger version mismatch')
    cache={r['id']:r for r in old['history']+old['revisions']} if old else {}
    if old:check(all(x['target_date'] in dates for x in old['history']),'history shrink')
    prices={}
    def derive(p):
        pid=p['prediction_id'];t=p['target_date']
        check(re.fullmatch('[0-9a-f]{64}',pid) and pid==sha(encoded({k:p[k] for k in KEYS})),'record hash '+t)
        check(p['model']=='J4_joint' and p['bundle_id']==j4.HASH,'J4 version '+t)
        snap=read(root/'data/mrv/j4-snapshots'/pid/'input-window.json')
        w=snap['rows'];ds=snap['sessions']
        check(ds==p['source_sessions'] and len(ds)==26 and ds[-1]==p['feature_date'] and snap['columns']==['high','low','close','vix'],'window '+t)
        check(len(w)==26 and sha(encoded(w))==p['input_hash'] and w[-1][2]==p['previous_close'],'snapshot '+t)
        check(all(str(cal.next_session(dt.date.fromisoformat(a)))==b for a,b in zip(ds,ds[1:]+[t])),'sessions '+t)
        n,s,g=j4.infer(bundle,j4.features(w,bundle))
        ev=bool(p['events'])
        check(abs(p['score_nonmild']-n)<1e-12 and abs(p['score_severe']-s)<1e-12 and g==p['model_grade'] and p['final_grade']==('severe' if ev else g),'baseline parity '+t)
        for day,row in reversed(list(zip(ds,w))):
            prices.setdefault(day,(row[1],row[2],pid))
        good=healthy(p)
        why=evaluate(w,n,s,HEADS,raw=int(g!='light'),event=ev,calendar_ok=good)
        if why=='OUT_OF_SCOPE':
            why='EVENT' if ev else 'BASE' if g!='light' else 'HIGH_VIX' if w[-1][3]>20 else 'CALENDAR_HOLD'
        mod='moderate' if why in ('S1','S2HL','E3') else g
        opened=dt.datetime.combine(dt.date.fromisoformat(t),dt.time(9,30),tzinfo=NY)
        source_time=dt.datetime.fromisoformat(p['generated_utc'])
        check(source_time<=now and (source_time<opened)==(p['evidence_class']=='BEFORE_TARGET_OPEN'),'invalid forecast time '+t)
        record=dict(id=pid,target_date=t,asof=ds[-1],prev=w[-1][2],vix=w[-1][3],calendar_ok=good,
                    events=p['events'],base_grade=p['final_grade'],raw_grade=g,c1_grade=mod,
                    final_grade='severe' if ev else mod,reason=why)
        before=cache.get(pid)
        if before:
            check(all(before[k]==v for k,v in record.items()),'frozen signal conflict '+t)
            return dict(before)
        check(not old or not any(x['target_date']==t and x['id']!=pid for x in old['history']) or p.get('revision_of'),'first forecast changed')
        return dict(record,saved_utc=now.isoformat(),evidence='PREOPEN' if now<opened else 'REPLAY',actual=None)
    rows=[]
    for d in days:
        t=d['target_date'];check(dt.date.fromisoformat(t).isoformat()==t,'bad date')
        p=read(src/'predictions'/(t+'.json'))
        check(all(p[k]==d[k] for k in ['target_date','model_grade','final_grade','prediction_id','events','evidence_class']),'history mismatch '+t)
        rows.append(derive(p))
    revisions=list(old['revisions']) if old else []
    if latest['prediction_id']!=rows[-1]['id']:
        check(latest.get('revision_of')==rows[-1]['id'],'bad revision')
        r=derive(latest)
        if not any(x['id']==r['id'] for x in revisions):revisions.append(r)
    for d,r in zip(days,rows):
        t=r['target_date'];a=d['actual']
        if not a or t not in prices:
            check(not r['actual'],'missing prior settlement '+t)
            continue
        low,close,source=prices[t]
        check(a['prediction_id']==r['id'] and a['date']==t and a['previous_close']==r['prev'] and a['target_low']==low,'actual disagrees '+t)
        intra,end,hybrid=classify(r['prev'],low,close)
        check(intra==a['class'],'J4 actual mismatch '+t)
        result=dict(low=low,close=close,intraday=intra,close_grade=end,hybrid=hybrid,close_source_id=source)
        check(not r['actual'] or r['actual']==result,'frozen outcome conflict '+t)
        r['actual']=result
    obj=dict(model=MODEL,version=VERSION,parameters='2026 frozen',source_id=latest['prediction_id'],history=rows,revisions=revisions)
    atomic(dest,obj)
    print('C1_READY',dates[-1],len(rows),'settled',sum(r['actual'] is not None for r in rows))
    return obj

"""J4-LV-C1. Offline scoring only. No network or state changes."""
import math
def logit(p):
    p=max(1e-6,min(1-1e-6,p))
    return math.log(p/(1-p))
def avg(x):return sum(x)/len(x)
def slope(x):
    t=[i-(len(x)-1)/2 for i in range(len(x))]
    return sum(i*math.log(u) for i,u in zip(t,x))/sum(i*i for i in t)
def features(w,non,sev):
    if len(w)!=26 or not all(len(r)==4 and all(math.isfinite(v) and v>0 for v in r) and r[1]<=r[2]<=r[0] for r in w):
        raise ValueError("Expected 26 validated daily high,low,close,VIX rows in time order")
    if not(0<=non<=1 and 0<=sev<=1):raise ValueError("Bad J4 scores")
    h,l,c,v=zip(*w)
    f=dict(L_logv=math.log(v[-1]),J_non=logit(non),J_sev=logit(sev),P_flip=int((c[-1]-c[-2])*(c[-2]-c[-3])<0))
    for n in (5,10,20):
        m=avg(c[-n:]);p=avg(c[-n-3:-3]);q=avg(c[-n-6:-6])
        u=c[-n-1:]
        for k,z in dict(ret=c[-1]/u[0]-1,gap=c[-1]/m-1,slope=m/p-1,acc=m/p-p/q,dd=c[-1]/max(h[-n:])-1,rebound=c[-1]/min(l[-n:])-1,eff=(c[-1]-u[0])/sum(abs(i-j) for i,j in zip(u[1:],u))).items():
            f['T_'+k+str(n)]=z
    for n in (5,10): f['T_ma%d_%d'%(n,2*n)]=avg(c[-n:])/avg(c[-2*n:])-1
    for n in (3,5,10,20):
        for k,u in [('H',h),('L',l)]:
            f['H_'+k+'slope'+str(n)]=slope(u[-n:])
            f['H_'+k+'ret'+str(n)]=u[-1]/u[-1-n]-1
            f['H_lower'+k+str(n)]=sum(int(i<j) for i,j in zip(u[-n:],u[-n-1:-1]))/n
        f['H_fan'+str(n)]=slope(h[-n:])-slope(l[-n:])
    return f
def alarm(f,head):
    z=head['bias']
    for k,lo,hi,coef in head['terms']:
        z+=coef*max(lo,min(hi,f[k]))
    return z>head['cut_logit']
def evaluate(w,non,sev,params,*,raw,event,calendar_ok):
    if event or not calendar_ok or raw!=0:return 'OUT_OF_SCOPE'
    f=features(w,non,sev)
    h,l,c,v=zip(*w)
    if v[-1]>20:return 'OUT_OF_SCOPE'
    if v[-1]<=14:return 'PASS'
    if v[-1]<=16:
        return 'S1' if f['P_flip'] and avg(v[-5:])>=1.1*avg(v[-15:-10])-1e-10 else 'PASS'
    if v[-1]<=18:
        return 'S2HL' if alarm(f,params['HL']) and alarm(f,params['T']) else 'PASS'
    return 'E3' if abs(c[-1]/c[-2]-1)<=.003 and c[-1]>c[-6] else 'PASS'


HEADS={'T': {'cut_logit': -1.3358488904204147, 'bias': -7.768250296441092, 'terms': [['L_logv', 2.274617495117085, 2.990508623407329, 2.097046980802914], ['J_non', -3.219316127661529, -0.9060512564669883, 0.22413473368034295], ['J_sev', -5.722969940179705, -2.7775861758272216, -0.01974475292342788], ['P_flip', 0.0, 1.0, 0.419005930586683], ['T_acc10', -0.008733114117540455, 0.012702718431682688, -1.9892193286523494], ['T_acc20', -0.0044814690501939845, 0.006328636635924184, -22.799179929477926], ['T_acc5', -0.02024374764547169, 0.025889087650305464, 1.1017771861005452], ['T_dd10', -0.043849156903147626, 0.0, -2.828046061636232], ['T_dd20', -0.05553411650284552, 0.0, -1.7934953677097936], ['T_dd5', -0.03262414263066779, 0.0, -0.6211326014008168], ['T_eff10', -0.598941075947854, 0.9052015691648952, -0.056849544627133264], ['T_eff20', -0.37661964361081846, 0.7208493991201497, -0.03162531864543024], ['T_eff5', -0.9430579104714972, 1.0, -0.027140001757463336], ['T_gap10', -0.022125893408971625, 0.027656019900341458, -1.9781062645404863], ['T_gap20', -0.029854273782723543, 0.041074047476095644, -0.558357205862847], ['T_gap5', -0.01515430369262207, 0.018818756111084373, 0.506260828296635], ['T_ma10_20', -0.015111502816196864, 0.0219782317726337, 1.5155042321791086], ['T_ma5_10', -0.012648048354333278, 0.015090940615900432, -2.829462402849504], ['T_rebound10', 0.0003494512961578833, 0.06989249513040614, -1.6109789568225317], ['T_rebound20', 0.000772498094690164, 0.10820535996590787, -0.5595964191172658], ['T_rebound5', 0.00014119540193418436, 0.04613957480595858, 2.0395552230926937], ['T_ret10', -0.03871937338701691, 0.056493930835353146, -0.17303276713153276], ['T_ret20', -0.047465713508166384, 0.08223761865981916, -0.04540948853225506], ['T_ret5', -0.0289521407163569, 0.04275356027721241, -0.02008619495430254], ['T_slope10', -0.011963398701488553, 0.01510199255421324, 0.8258110789869803], ['T_slope20', -0.007381740359419369, 0.012143579015882207, -4.334423999968657], ['T_slope5', -0.016569693592859248, 0.022837965943875917, -2.18009819097612]]}, 'HL': {'cut_logit': -1.2910110133884727, 'bias': -7.860100846744936, 'terms': [['L_logv', 2.274617495117085, 2.990508623407329, 2.127255405966097], ['J_non', -3.219316127661529, -0.9060512564669883, 0.22095212342684842], ['J_sev', -5.722969940179705, -2.7775861758272216, -0.014551925778028755], ['P_flip', 0.0, 1.0, 0.41423692799138995], ['H_Hret10', -0.03779127666395114, 0.05116746458506129, -0.02430337156956747], ['H_Hret20', -0.04788339178151165, 0.07579560023701724, -0.7579353043807213], ['H_Hret3', -0.022385122674307967, 0.029487889268156195, -0.05678455674246833], ['H_Hret5', -0.027902988929924943, 0.03832180530656671, -0.7646655602881727], ['H_Hslope10', -0.004414040094441568, 0.005238669529233509, -10.499104803261522], ['H_Hslope20', -0.002699772426915911, 0.004076534664024949, 2.9424063280818014], ['H_Hslope3', -0.009596866726967067, 0.01107576950628297, -5.413585153538332], ['H_Hslope5', -0.006929967928110916, 0.008955165514335228, -5.437198654918603], ['H_Lret10', -0.04088425052334876, 0.05998799155653071, 0.09444890595807988], ['H_Lret20', -0.05060964720651149, 0.08970792774120787, -0.719907336511272], ['H_Lret3', -0.024041074308399947, 0.03187338178589872, -1.341831174481781], ['H_Lret5', -0.031515368739404484, 0.043923025471054006, -0.7917445501881146], ['H_Lslope10', -0.004879572021309286, 0.006267057253918541, -11.566158887731921], ['H_Lslope20', -0.0028710547500898523, 0.004679726437501563, -2.02522899644009], ['H_Lslope3', -0.010343248358463732, 0.013027207003761372, 1.0658282774220098], ['H_Lslope5', -0.007565339120253055, 0.009919489530320444, -3.328737590851826], ['H_fan10', -0.001676751451928384, 0.0012370830233165244, 81.44385175767601], ['H_fan20', -0.0008530231836255483, 0.0006531672906645302, 154.70181345445974], ['H_fan3', -0.006519761566715152, 0.0063691336231491685, -18.038853626188466], ['H_fan5', -0.0035967403445283474, 0.002968263541007771, -2.7770632748117463], ['H_lowerH10', 0.1, 0.8, -0.17328181844145582], ['H_lowerH20', 0.2, 0.7, -0.18981987332933514], ['H_lowerH3', 0.0, 1.0, 0.08835752841820448], ['H_lowerH5', 0.0, 1.0, 0.022439520037061133], ['H_lowerL10', 0.1, 0.8, 0.12024259668416812], ['H_lowerL20', 0.15, 0.7, 0.2695014379139931], ['H_lowerL3', 0.0, 1.0, 0.027757664706086076], ['H_lowerL5', 0.0, 0.9159999999999855, 0.03783239819481782]]}}
VERSION='C1-1.0-8ae690bc9a86'
if __name__=='__main__':build(ROOT,dt.datetime.now(UTC))
