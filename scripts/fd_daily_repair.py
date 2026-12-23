"""FD daily v1.0. Yahoo adjusted day bars only. Never writes account/ledger files."""
import hashlib
import json
import math
import os
import re
import time
import urllib.error
import urllib.parse
import urllib.request
from datetime import date, datetime, time as clock, timedelta, timezone
from pathlib import Path
from zoneinfo import ZoneInfo

NY = ZoneInfo('America/New_York')
OHLC = ('open','high','low','close')
CORE = Path('exports/official/FD-M3180125-SP500-TOP3-engine')
INDEX = {'^GSPC','^NDX','^SOX','^VIX'}

def require(ok, why):
    if not ok:
        raise ValueError('HOLD_FD_DAILY: '+why)

def digest(obj):
    return hashlib.sha256(json.dumps(obj,sort_keys=True,allow_nan=False,
                                      separators=(',',':')).encode()).hexdigest()

def load(f):
    return json.loads(f.read_bytes())

def number(x):
    return type(x) in (float,int) and math.isfinite(x)

def usable(row, symbol, day):
    if not isinstance(row,dict) or row.get('date') != day:
        return False
    if not all(number(row.get(k)) and row[k]>0 for k in OHLC):
        return False
    v=row.get('volume')
    return (row['low']<=min(row['open'],row['close']) and
            row['high']>=max(row['open'],row['close']) and
            number(v) and v>=0 and int(v)==v and (symbol in INDEX or v>0))

def et(ts):
    return datetime.fromtimestamp(ts,NY)

def chart(symbol,query):
    url=('https://query1.finance.yahoo.com/v8/finance/chart/'+
         urllib.parse.quote(symbol,safe='')+'?'+query)
    req=urllib.request.Request(url,headers={'User-Agent':'Mozilla/5.0','Accept':'application/json'})
    with urllib.request.urlopen(req,timeout=7) as f:
        require(f.url==url,'unexpected redirect')
        return json.loads(f.read(200000))

def parse(data,symbol,day,expected,early=False):
    require(day<=expected,"future bar")
    c=data['chart']
    require(not c.get('error') and len(c['result'])==1,'chart error')
    res=c['result'][0]
    meta=res['meta']
    require(meta['symbol']==symbol and meta['dataGranularity']=='1d'
            and meta['currency']=='USD' and meta['exchangeTimezoneName'] in
            ('America/New_York','America/Chicago'),'wrong instrument or interval')
    require(meta['instrumentType'] in (('INDEX',) if symbol in INDEX else ('EQUITY','ETF')),
            'instrument type')
    times=res['timestamp']
    ds=[et(t).date().isoformat() for t in times]
    require(ds.count(day)==1,'no unique target day')
    i=ds.index(day)
    quote=res['indicators']['quote'][0]
    raw={k:quote[k][i] for k in OHLC+('volume',)}
    raw['date']=day
    require(usable(raw,symbol,day),'invalid raw bar')
    adj=res['indicators']['adjclose'][0]['adjclose'][i]
    require(number(adj) and adj>0,'missing adjusted close')
    factor=adj/raw['close']
    if symbol in INDEX:
        require(abs(factor-1)<1e-6,'adjusted index mismatch')
    # Reject Yahoo's synthetic last quote when it is attached to an older session.
    if i==len(ds)-1:
        rt=et(meta['regularMarketTime'])
        require(rt.date().isoformat()>=day,'stale market time')
        if rt.date().isoformat()==day:
            require(rt.time()>=(clock(12,59) if early else clock(15,59)) and
                    abs(raw['close']-meta['regularMarketPrice'])<=max(.011,raw['close']*2e-6),
                    'last price mismatch')
        else:
            require(et(times[i]).hour in (9,10),'unverified earlier day')
    result=dict(raw)
    for k in OHLC:
        result[k]=round(raw[k]*factor,6)
    require(usable(result,symbol,day),'invalid adjusted bar')
    return result

# Standalone unedited Yahoo daily response from before the next open.
# The four prices, volume and adjusted close matched a separate Yahoo
# historical response for that session. No account or MRV runtime dependency.
def archived_spx():
    raw=json.loads(r'''{"chart":{"result":[{"meta":{"currency":"USD","symbol":"^GSPC","exchangeName":"SNP","isCMEFuture":false,"fullExchangeName":"SNP","instrumentType":"INDEX","firstTradeDate":-1325583000,"regularMarketTime":1797975415,"hasPrePostMarketData":false,"gmtoffset":-18000,"timezone":"EST","exchangeTimezoneName":"America/New_York","regularMarketPrice":7318.07,"regularMarketChangePercent":-0.423,"fulldayPrice":7318.07,"fulldayChange":-31.09,"fulldayChangePercent":-0.423,"fiftyTwoWeekHigh":7844.52,"fiftyTwoWeekLow":6316.91,"regularMarketDayHigh":7322.54,"regularMarketDayLow":7277.36,"regularMarketVolume":2678926000,"longName":"S&P 500","shortName":"S&P 500","chartPreviousClose":7301.33,"priceHint":2,"currentTradingPeriod":{"pre":{"timezone":"EST","start":1798016400,"end":1798036200,"gmtoffset":-18000},"regular":{"timezone":"EST","start":1798036200,"end":1798059600,"gmtoffset":-18000},"post":{"timezone":"EST","start":1798059600,"end":1798074000,"gmtoffset":-18000}},"dataGranularity":"1d","range":"1d","validRanges":["1d","5d","1mo","3mo","6mo","1y","2y","5y","10y","ytd","max"]},"timestamp":[1797975415],"indicators":{"quote":[{"close":[7318.06982421875],"low":[7277.35986328125],"open":[7313.68017578125],"high":[7322.5400390625],"volume":[2678926000]}],"adjclose":[{"adjclose":[7318.06982421875]}]}}],"error":null}}''')
    require(digest(raw)=='e03e3c9cb8b6c2e621709efdb6a39c83e0f06dbd2dc28cad25efa29229e4eb2a','archive integrity')
    return parse(raw,'^GSPC','2026-12-22','2026-12-22')

def agree_with_overlap(data,symbol,d,value):
    chart_data=data['chart']
    require(not chart_data.get('error') and len(chart_data['result'])==1,'unverified overlap')
    record=chart_data['result'][0]
    require(record['meta']['symbol']==symbol and record['meta']['dataGranularity']=='1d','bad overlap')
    ds=[et(x).date().isoformat() for x in record['timestamp']]
    require(ds.count(d)==1,'missing overlap')
    i=ds.index(d)
    q=record['indicators']['quote'][0]
    c=q['close'][i]
    adj=record['indicators']['adjclose'][0]['adjclose'][i]
    ratio=adj/c if number(adj) and number(c) and c>0 else 1
    for field in OHLC:
        x=q[field][i]
        if number(x):
            require(math.isclose(value[field],x*ratio,rel_tol=2e-6,abs_tol=1e-5),'OHLC conflict')

def request_day(symbol,d,latest,early=False):
    start=datetime.combine(date.fromisoformat(d),clock(),NY)
    bounds='period1=%d&period2=%d'%(start.timestamp(),(start+timedelta(days=1)).timestamp())
    suffix='&interval=1d&includePrePost=false'
    opts=['range=1mo',bounds]
    if d==latest:
        opts=['range=1d','range=5d',bounds]
    for opt in opts:
        try:
            val=parse(chart(symbol,opt+suffix),symbol,d,latest,early)
            if opt=='range=1d':
                agree_with_overlap(chart(symbol,'range=5d'+suffix),symbol,d,val)
            # A dated short request sometimes assigns today's values to an
            # older timestamp. Never promote that response on its own.
            if opt==bounds and d<datetime.now(NY).date().isoformat():
                other=parse(chart(symbol,'range=3mo'+suffix),symbol,d,latest,early)
                require(all(math.isclose(other[k],val[k],rel_tol=2e-6) for k in OHLC),
                        'conflicting historical values')
            return val,'yahoo-'+opt
        except urllib.error.HTTPError as exc:
            if exc.code in (401,403,429):
                raise
        except (OSError,ValueError,TypeError,KeyError,IndexError,OverflowError):
            pass
    return None,'missing'


def pending(root,track,expected,calendar):
    here=root/CORE/track/'runtime/current'
    acct=load(here/'account_state.json')
    require(isinstance(acct['positions'],dict),'position schema')
    hard=set(acct['positions'])|INDEX
    if track=='forward':
        last=load(here/'manifest.json')['last_committed_date']
        require(acct['date']==last,'account date mismatch')
        orders=load(here/'pending_orders.json')
        require(isinstance(orders,list),'order schema')
        hard.update(o['symbol'] for o in orders)
    else:
        require(track=='live','unknown track')
        last=load(here/'runtime_state.json')['last_committed_market_date']
        # Owner-confirmed fills can precede the corresponding EOD close.
        journal=here.parent/'history/transactions.jsonl'
        for line in journal.read_text().splitlines():
            if line.strip():
                fill=json.loads(line)
                if last<fill['trade_date']<=expected:
                    hard.add(fill['symbol'])
    start=date.fromisoformat(last)
    require(last<expected and calendar.is_session(start) and
            calendar.is_session(date.fromisoformat(expected)),'invalid session span')
    days=[]
    while start.isoformat()<expected:
        start=calendar.next_session(start)
        days.append(start.isoformat())
        require(len(days)<=30,'catch-up limit exceeded')
    return last,days,hard

def repair(root,track,expected,existing,merged,byfile,downloaded,write,original_gate=None):
    from e1r_engine.live_calendar import load_live_trading_calendar
    from resolve_fd_m3180125_latest_completed_session import latest_completed_session
    calendar=load_live_trading_calendar(root/'config/live_calendar/us_equity_calendar_v1.0.json')
    require(expected<=latest_completed_session(datetime.now(timezone.utc)),'incomplete session')
    last,days,hard=pending(root,track,expected,calendar)
    names={s:f for f,s in byfile.items()}
    require(len(names)==len(merged) and set(merged)==set(existing)==set(byfile)
            and hard<=set(names),'required symbol outside catalogue')
    require(all(re.fullmatch(r'\^?[A-Z0-9.-]{1,20}',s) for s in names),'unexpected ticker')
    # Candidate coverage uses the last effective membership intersected with
    # the existing catalogue. It never feeds a membership list to the engine.
    pool=root/'data'/('fw_universe' if track=='forward' else 'live_universe')
    ptr=load(pool/'state/current.json')
    ident=ptr['snapshot_id']
    require(re.fullmatch(r'[A-Za-z0-9_-]+',ident),'unexpected snapshot id')
    snap=load(pool/'snapshots'/(ident+'.json'))
    require(snap['content_hash']==ptr['content_hash'] and snap['track']==track,'membership mismatch')
    candidates=set(snap['effective_membership']).intersection(names)-hard
    previous={s:next((x for x in reversed(existing[f]) if x['date']==last),None)
              for s,f in names.items()}
    active={s for s in candidates if usable(previous[s],s,last)}
    require(active or not candidates,'no coverage baseline')
    rows={s:{v['date']:v for v in merged[f] if v['date']>=last} for s,f in names.items()}
    def ready(s,d):
        return usable(rows[s].get(d),s,d)
    directory=os.getenv('FD_BAR_CACHE')
    path=Path(directory)/'bars.json' if directory else None
    signature=digest([1,track,last,sorted(names),previous])
    old={}
    if path and path.is_file():
        try:
            package=load(path)
            item=package['data']
            if (digest(item)==package['digest'] and item['signature']==signature
                and item['through']<=expected and isinstance(item['bars'],dict)):
                old=item
            else:
                print('FD_CACHE_IGNORED: different baseline')
        except (KeyError,TypeError,OSError,ValueError):
            print('FD_CACHE_IGNORED: unreadable')
    used=[]
    def accept(s,d,v,source):
        require(not ready(s,d) and d in days and usable(v,s,d),'invalid repair')
        row={k:v[k] for k in OHLC+('date','volume')}
        rows[s][d]=row
        f=names[s]
        merged[f]=sorted([r for r in merged[f] if r['date']!=d]+[row],key=lambda r:r['date'])
        used.append([s,d,source])
    def anchor(s):
        a=rows[s].get(last)
        return a['close'] if usable(a,s,last) else None
    def aligned(x,y):
        return number(x) and number(y) and math.isclose(x,y,rel_tol=2e-6,abs_tol=1e-6)
    def checkpoint():
        if not path:return
        bars={s:{d:rows[s][d] for d in days if ready(s,d)} for s in names}
        item=dict(signature=signature,through=expected,bars=bars,
                  anchors={s:anchor(s) for s in names})
        write(path,{'data':item,'digest':digest(item)})
    def gaps(group):
        return [(s,d) for d in days for s in sorted(group) if not ready(s,d)]
    for s,d in gaps(set(names)):
        v=old.get('bars',{}).get(s,{}).get(d)
        if not usable(v,s,d):continue
        if s not in INDEX:
            # A new ex-date may change the entire adjusted history.
            if not aligned(old.get('anchors',{}).get(s),anchor(s)):continue
            if old['through']!=expected:
                frame=downloaded.get(s)
                if frame is None or last not in set(frame['date']) or not ready(s,expected):
                    continue
        accept(s,d,v,'verified-cache')
    if '2026-12-22' in days and not ready('^GSPC','2026-12-22'):
        accept('^GSPC','2026-12-22',archived_spx(),'archived-yahoo-1d-20261222')
    checkpoint()
    todo=gaps(hard)+gaps(active)+gaps(candidates-active)
    limit=time.monotonic()+135
    attempts=0
    for s,d in todo:
        if attempts>=36 or time.monotonic()>limit:break
        attempts+=1
        try:
            v,why=request_day(s,d,expected,date.fromisoformat(d) in calendar.early_close_sessions)
        except urllib.error.HTTPError as exc:
            print('FD_PROVIDER_STOP',exc.code)
            break
        if v:
            # Avoid splicing a stock into an unknown adjustment regime.
            if s not in INDEX:
                frame=downloaded.get(s)
                if frame is None or last not in set(frame['date']) or not ready(s,last):
                    continue
            accept(s,d,v,why)
            if s in hard:checkpoint()
        time.sleep(.18)
    checkpoint()
    gate_error=None
    if original_gate:
        try:
            original_gate()
        except RuntimeError as exc:
            gate_error=exc
        rows={s:{v['date']:v for v in merged[f] if v['date']>=last} for s,f in names.items()}
        checkpoint()
    miss=gaps(hard)
    other=gaps(candidates)
    broad=[d for d in days if len([s for s in active if not ready(s,d)])>len(active)*.02]
    report=dict(track=track,last=last,through=expected,dates=days,repairs=used,required_missing=miss,
                ordinary_missing=other,baseline_size=len(active),low_coverage_dates=broad,
                status='HOLD' if miss or broad or gate_error else 'PASS')
    print('FD_RECOVERY='+json.dumps(report,separators=(',',':')),flush=True)
    if directory:write(Path(directory).parent/('fd-gaps-'+track+'.json'),report)
    if gate_error:raise gate_error
    if miss or broad:
        raise RuntimeError('HOLD_FD_PRICE_GAPS: '+str(miss[:16])+' low coverage: '+str(broad))


def verify(track,report_path,latest):
    import subprocess
    import check_fd_m3180125_track_session_complete as done
    from e1r_engine.live_calendar import load_live_trading_calendar
    report=load(Path(report_path))
    require(track in ('forward','live') and report['status']=='PASS'
            and report['track']==track and report['through']==latest,'invalid recovery report')
    runtime=CORE/track/'runtime'
    def git(*args):
        return subprocess.check_output(['git',*args])
    def original(p):
        return git('show','HEAD:'+str(p))
    base=(runtime/'current'/('manifest.json' if track=='forward' else 'runtime_state.json'))
    key='last_committed_date' if track=='forward' else 'last_committed_market_date'
    last=json.loads(original(base))[key]
    require(load(base)[key]==latest and last==report['last'],'wrong runtime date')
    calendar=load_live_trading_calendar(Path('config/live_calendar/us_equity_calendar_v1.0.json'))
    walked=[]
    current=last
    while current<latest:
        current=calendar.next_session(date.fromisoformat(current)).isoformat()
        walked.append(current)
        if track=='forward':
            require(done.forward_complete(current),'missing forward day '+current)
        else:
            f=runtime/'daily'/current/'manifest.json'
            m=load(f)
            require(m['market_date']==current and m['validation_status']=='PASS' and
                    done.artifacts_match(f,m['files'],False),'missing live day '+current)
    require(walked==report['dates'] and current==latest,'incomplete catchup')
    if track=='live':require(done.live_complete(latest),'live not current')
    # Existing daily audit records are immutable. New daily directories only.
    changed=git('diff','--no-renames','--name-only','HEAD','--',str(runtime/'daily'))
    require(not changed.strip(),'existing daily artifact modified')
    for name in git('ls-tree','-r','--name-only','HEAD','--',str(runtime/'history')).decode().splitlines():
        f=Path(name)
        before=original(f)
        after=f.read_bytes()
        if before==after:continue
        if name.endswith('.jsonl'):
            def records(x):return [json.loads(s) for s in x.splitlines() if s.strip()]
            a,b=records(before),records(after)
        elif f.name=='equity_curve.json':
            a,b=json.loads(before),json.loads(after)
            require(isinstance(a,list) and isinstance(b,list),'unexpected equity records')
        else:
            raise RuntimeError('HOLD: unrecognized history change '+name)
        if track=='live':
            require(b==a,'owner ledger changed '+name)
        require(b[:len(a)]==a,'history rewritten '+name)
    print('FD_CONTINUITY_PASS',track,last,'->',latest,'dates',walked)

if __name__=='__main__':
    import sys
    verify(*sys.argv[1:])
