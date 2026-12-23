"""Run frozen J4 without executing legacy LINEAR4. Standard library; no training at runtime."""
import gzip,math,re
import argparse,datetime as dt,hashlib,json,sys,traceback,uuid,zipfile,shutil
from pathlib import Path
import run as io
import event_calendar as ec
import j4_model as model
ROOT=io.ROOT;UTC=io.UTC;BASE='exports/mrv/j4';MODEL='J4_joint';CLASSES=('light','moderate','severe')
def window(t,target,events):
    return sorted({(r['date'],r['event'],'发布日' if r['date']==str(target) else '发布后首个交易日') for r in events if str(t)<=r['date']<=str(target)})
def rows(cal,t,spx,vix):
    ds=io.prior_sessions(cal,t,26)
    return ds,[[spx[d]['high'],spx[d]['low'],spx[d]['close'],vix[d]] for d in ds]
def selftest(root):
    b=model.bundle(root);fixtures=io.read(root/'config/mrv/J4-golden.json')
    if len(fixtures)<40:raise ValueError('GOLDEN_INCOMPLETE')
    for date,ww,n,s,g in fixtures:
        a,h,c=model.infer(b,model.features(ww,b))
        if max(abs(a-n),abs(h-s))>1e-12 or c!=g:raise ValueError('J4_PARITY:'+date)
    for low,expected in [(98.8,'light'),(98.799,'moderate'),(97.5,'moderate'),(97.499,'severe')]:
        if model.label(100,low)[1]!=expected:raise ValueError('J4_BOUNDARY')
    if window('2026-04-02','2026-04-06',[{'date':'2026-04-03','event':'NFP'}])!=[('2026-04-03','NFP','发布后首个交易日')]:raise ValueError('J4_HOLIDAY')
    return {'model':MODEL,'golden':len(fixtures),'status':'PASS'}
def check_year(root,cal,year):
    first=dt.date(year,1,1)
    if first<cal.coverage_start or dt.date(year,12,31)>cal.coverage_end:raise ValueError('TRADING_CALENDAR_YEAR_NOT_COVERED')
    while not cal.is_session(first):first+=dt.timedelta(days=1)
    t=first-dt.timedelta(days=1)
    while not cal.is_session(t):t-=dt.timedelta(days=1)
    ds=io.prior_sessions(cal,t,26)
    if cal.next_session(t)!=first or len(set(ds))!=26 or max(ds)!=str(t) or t.year!=year-1:raise ValueError('J4_YEAR_BOUNDARY')
    if len(window(t,first,[{'date':str(t),'event':'CPI'},{'date':str(first),'event':'NFP'}]))!=2:raise ValueError('J4_YEAR_EVENTS')
    return dict(selftest(root),year=year,feature_date=str(t),target_date=str(first),evidence_class='ENGINEERING_ONLY')
YEAR_URL='https://query1.finance.yahoo.com/v8/finance/chart/%5EGSPC?range=1y&interval=1d&includePrePost=false'
DAY_URL=YEAR_URL.replace('range=1y','range=1d')
VIX_URL='https://cdn.cboe.com/api/global/us_indices/daily_prices/VIX_History.csv'
FACT_KEYS=('model bundle_id feature_date target_date previous_close source_sessions input_hash '
           'events score_nonmild score_severe model_grade final_grade thresholds '
           'probabilities probability_status').split()

def require(ok, reason):
    if not ok:
        raise ValueError(reason)

def bar(blob, day, span):
    # Call io.yahoo first to check symbol, zone, granularity and OHLC consistency.
    result=json.loads(blob)['chart']['result'][0]
    meta=result['meta']
    require(meta.get('range')==span and meta.get('instrumentType')=='INDEX','SPX_WRONG_SERIES')
    stamps=result['timestamp']
    idx=[i for i,ts in enumerate(stamps) if dt.datetime.fromtimestamp(ts,io.NY).date()==day]
    require(len(idx)==1 and (span!='1d' or len(stamps)==1),'SPX_DATE_MISMATCH:'+str(day))
    q=result['indicators']['quote'][0]
    values={k:q[k][idx[0]] for k in ('open','high','low','close')}
    for name,value in values.items():
        if name=='close' and span=='1y' and value is None:
            continue
        require(type(value) in (float,int) and math.isfinite(value) and value>0,'SPX_INVALID:'+name)
    return values

def read_spx(blob,t,one_day):
    spx=io.yahoo(blob,'^GSPC')
    key=str(t)
    if key in spx:
        return spx
    partial=bar(blob,t,'1y')
    require(partial['close'] is None,'SPX_NOT_NULL_CLOSE')
    single=one_day()
    full=io.yahoo(single,'^GSPC')
    row=bar(single,t,'1d')
    require(set(full)=={key},'SPX_1D_INCOMPLETE')
    for field in ('open','high','low'):
        require(row[field]==partial[field],'SPX_1D_MISMATCH:'+field)
    # Patch only the in-memory T close. Both raw responses remain untouched.
    spx[key]=dict(partial,close=row['close'])
    return spx

def market_inputs(cal,t,raw):
    sp,src=io.fetch(YEAR_URL,raw,'SPX')
    def supplement():
        one,meta=io.fetch(DAY_URL,raw,'SPX_1D')
        src['close_fallback']=dict(meta,date=str(t),verified=['open','high','low'])
        return one
    spx=read_spx(sp,t,supplement)
    if 'close_fallback' in src:
        print('SPX_CLOSE_VERIFIED_1D='+str(t))
    vx,vsrc=io.fetch(VIX_URL,raw,'VIX')
    ds,w=rows(cal,t,spx,io.cboe(vx))
    return ds,w,spx,dict(SPX=src,VIX=vsrc)

def archive_inputs(root,p,cal,t,target,b,now):
    pid=io.digest(io.encoded({k:p[k] for k in FACT_KEYS}))
    require(p['prediction_id']==pid and p['model']==MODEL and p['bundle_id']==model.HASH
            and p['thresholds']==b['cut'] and p['feature_date']==str(t)
            and p['target_date']==str(target),'J4_RECORD_MISMATCH')
    generated=dt.datetime.fromisoformat(p['generated_utc'])
    expected='BEFORE_TARGET_OPEN' if generated<io.moment(target,9,30) else 'LATE_RECONSTRUCTION'
    require(io.moment(t,18)<=generated<=now and p['evidence_class']==expected,'J4_TIME_MISMATCH')
    folder=io.safe(root,'data/mrv/j4-snapshots/'+pid)
    saved=io.read(folder/'input-window.json')
    sources=p['sources']
    def original(meta,name,url):
        require(meta['raw']==name+'.gz' and meta['url']==url,'J4_SOURCE_MISMATCH:'+name)
        raw=gzip.decompress((folder/(name+'.gz')).read_bytes())
        require(io.digest(raw)==meta['sha256'],'J4_SNAPSHOT_MISMATCH:'+name)
        return raw
    src=sources['SPX']
    spx=read_spx(original(src,'SPX',YEAR_URL),t,
                 lambda:original(src['close_fallback'],'SPX_1D',DAY_URL))
    vix=io.cboe(original(sources['VIX'],'VIX',VIX_URL))
    ds,w=rows(cal,t,spx,vix)
    require(saved==dict(sessions=ds,columns=['high','low','close','vix'],rows=w)
            and ds==p['source_sessions'] and io.digest(io.encoded(w))==p['input_hash']
            and w[-1][2]==p['previous_close'],'J4_INPUT_MISMATCH')
    return ds,w,spx,sources,folder

def run(root,out,now):
    cal=io.live_calendar.load_live_trading_calendar(root/'config/live_calendar/us_equity_calendar_v1.0.json')
    b=model.bundle(root);t=io.latest_completed(cal,now);target=cal.next_session(t)
    raw=out/'raw';raw.mkdir();ev,health,provenance=ec.load(root,out,now,target,io.fetch,io.safe,io.write)
    if t.year!=target.year:
        prev=ec.read_active(root,io.safe,max(now,dt.datetime.now(UTC)),t.year)
        if not prev:raise ValueError('PREVIOUS_YEAR_EVENT_CALENDAR_MISSING')
        ev=prev['events']+ev;io.write(out/'prior-year-calendar-used.json',prev)
    evs=window(t,target,ev)
    base=io.safe(root,BASE)
    first=base/'predictions'/(str(target)+'.json')
    stored=io.read(first) if first.exists() else None
    cached=None
    if stored is not None:
        # Prefer the published revision, if any; never silently roll back a revision.
        chosen=stored
        if (base/'latest.json').exists():
            last=io.read(base/'latest.json')
            if last['target_date']==str(target) and last.get('is_revision'):
                rid=last['prediction_id']
                require(re.fullmatch('[0-9a-f]{64}',rid),'BAD_REVISION_ID')
                chosen=io.read(base/'revisions'/str(target)/(rid+'.json'))
                require(chosen['revision_of']==stored['prediction_id'] and chosen['prediction_id']==rid,
                        'REVISION_LINK_MISMATCH')
        ds,w,spx,sources,cached=archive_inputs(root,chosen,cal,t,target,b,now)
        n,s,g=(chosen[k] for k in ('score_nonmild','score_severe','model_grade'))
        print('J4_REUSE_VERIFIED='+str(target)+' NO_NEW_INFERENCE')
    else:
        ds,w,spx,sources=market_inputs(cal,t,raw)
        n,s,g=model.infer(b,model.features(w,b))
    # An approved calendar change can still create a separate overlay revision.
    final='severe' if evs else g
    now2=dt.datetime.now(UTC);opened=io.moment(target,9,30)
    facts=dict(model=MODEL,bundle_id=model.HASH,feature_date=str(t),target_date=str(target),previous_close=w[-1][2],source_sessions=ds,input_hash=io.digest(io.encoded(w)),events=evs,score_nonmild=n,score_severe=s,model_grade=g,final_grade=final,thresholds=b['cut'],probabilities=None,probability_status='NOT_CALIBRATED')
    pid=io.digest(io.encoded(facts))
    rev=stored is not None and stored['prediction_id']!=pid
    record=base/'revisions'/str(target)/(pid+'.json') if rev else first
    if record.exists():
        p=io.read(record)
        require(p['prediction_id']==pid and io.encoded({k:p[k] for k in FACT_KEYS})==io.encoded(facts),
                'J4_EXISTING_RECORD_CONFLICT')
    else:
        p=dict(facts,prediction_id=pid,generated_utc=now2.isoformat(),evidence_class='BEFORE_TARGET_OPEN' if now2<opened else 'LATE_RECONSTRUCTION',target_close_utc=io.moment(target,13 if target in cal.early_close_sessions else 16).astimezone(UTC).isoformat(),data_ready_utc=io.moment(target,18).astimezone(UTC).isoformat(),calendar_health=health,sources=sources,event_calendar_sha256=io.digest(io.encoded(ev)))
        if rev:p['revision_of']=stored['prediction_id']
        io.write(out/'input-window.json',dict(sessions=ds,columns=['high','low','close','vix'],rows=w))
        dest=io.safe(root,'data/mrv/j4-snapshots/'+pid)
        dest.mkdir(parents=True,exist_ok=True)
        for src in [*(cached or raw).glob('*.gz'),out/'event-calendar-used.json',out/'prior-year-calendar-used.json',out/'input-window.json']:
            if not src.exists():continue
            dst=dest/src.name
            if dst.exists():
                require(dst.read_bytes()==src.read_bytes(),'J4_SNAPSHOT_CONFLICT:'+src.name)
            else:
                with dst.open('xb') as fp:fp.write(src.read_bytes())
        io.write(record,p,True)
    # Maintain actuals from the verified annual response even on a reuse run.
    history=[]
    retry=None
    for path in sorted((base/'predictions').glob('*.json')):
        orig=io.read(path);d=orig['target_date'];ap=base/'actuals'/(d+'.json')
        if not ap.exists() and now>=io.moment(dt.date.fromisoformat(d),18):
            prices,source=spx,sources['SPX']
            if d not in prices and cached:
                if retry is None:
                    retry=({},None)
                    try:
                        blob,info=io.fetch(YEAR_URL,raw,'SPX_ACTUALS')
                        retry=(io.yahoo(blob,'^GSPC'),info)
                    except Exception as err:
                        print('::warning::J4_ACTUALS_RETRY_FAILED '+str(err))
                prices,source=retry
            if d in prices:
                loss,grade=model.label(orig['previous_close'],prices[d]['low'])
                io.write(ap,dict(date=d,loss=loss,**{'class':grade},target_low=prices[d]['low'],previous_close=orig['previous_close'],prediction_id=orig['prediction_id'],model=MODEL,source=source,recorded_utc=now2.isoformat()),True)
            else:
                print('::warning::J4_ACTUAL_PENDING '+d)
        history.append(dict({k:orig[k] for k in ['model','target_date','model_grade','final_grade','evidence_class','events','prediction_id']},actual=io.read(ap) if ap.exists() else None))
    # The public index may grow or fill a previously null outcome, never lose a record.
    index=base/'history.json'
    if index.exists():
        by_day={item['target_date']:item for item in history}
        for past in io.read(index):
            current=by_day.get(past['target_date'])
            require(current and (current==past or (past['actual'] is None and
                    dict(current,actual=None)==past)),'HISTORY_CONFLICT:'+past['target_date'])
    for name,value in [('history',history),('latest',dict(p,is_revision=rev))]:
        path=base/(name+'.json')
        if not path.exists() or io.read(path)!=json.loads(io.encoded(value)):io.write(path,value)
    status=dict(status='READY',model=MODEL,target_date=str(target),feature_date=str(t),prediction_id=pid,checked_utc=now2.isoformat(),calendar_health=health,run_mode='REUSE_VERIFIED' if cached else 'NEW_INFERENCE')
    io.write(base/'status.json',status);io.write(out/'prediction.json',p);io.write(out/'result.json',status)
    print('J4_DAILY=READY TARGET='+str(target))

def main():
    ap=argparse.ArgumentParser();ap.add_argument('--self-test',action='store_true');ap.add_argument('--report-root',type=Path,default=Path.home()/'UEIS-MRV/reports/step4');a=ap.parse_args()
    if a.self_test: print(json.dumps(selftest(ROOT)));return
    now=dt.datetime.now(UTC);out=a.report_root/('MRV-J4-'+now.strftime('%Y%m%dT%H%M%SZ')+'-'+uuid.uuid4().hex[:6]);out.mkdir(parents=True)
    try:run(ROOT,out,now)
    except Exception as ex:
        status=dict(status='BLOCKED',model=MODEL,checked_utc=dt.datetime.now(UTC).isoformat(),error=str(ex))
        io.write(out/'result.json',status);io.write(ROOT/BASE/'status.json',status);raise
    finally:
        io.write(out/'manifest.json',{str(p.relative_to(out)):io.digest(p.read_bytes()) for p in out.rglob('*') if p.is_file()})
if __name__=='__main__':main()
