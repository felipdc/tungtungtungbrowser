"""Prepared Linux bench-pool workload used for the finalized trials.

Run with COUNT and a new RUN_NAME. Configure Brazilian proxies separately.
No cloud resources are created by this script.
"""
import asyncio,json,pathlib,time,subprocess,threading,os,sys,hashlib
from tungtungtungbrowser import Browser
from tungtungtungbrowser.capture import capture
from tungtungtungbrowser.x86sim import Runtime
from tungtungtungbrowser.resources import counters,summarize
# Use an output directory outside the source checkout. Proxy metrics are optional.
ROOT=pathlib.Path(os.environ.get('TTT_BENCH_OUTPUT', str(pathlib.Path.home()/'ttt-benchmark')))
ROOT.mkdir(parents=True, exist_ok=True)
def sample(stop,phones,dest):
 runtime=Runtime(); groups={}
 for phone in phones:
  scope=(runtime.catalog/'var'/('run-a64-'+phone)/'scope').read_text().strip()
  c=subprocess.check_output(['systemctl','--user','show',scope,'-p','ControlGroup','--value'],env=runtime.environment(),text=True).strip()
  groups[phone]=pathlib.Path('/sys/fs/cgroup'+c)
 with (dest/'samples.jsonl').open('w') as f:
  while not stop.is_set():
   row={'time':time.time(),'monotonic':time.monotonic(),'phones':{}}
   mem={k:int(v.split()[0])*1024 for k,v in [l.split(':') for l in pathlib.Path('/proc/meminfo').read_text().splitlines() if ':' in l]}
   row['host_memory']=mem
   row['host_cpu']=[int(x) for x in pathlib.Path('/proc/stat').read_text().splitlines()[0].split()[1:]]
   row['pressure']={k:pathlib.Path('/proc/pressure/'+k).read_text().strip() for k in ['cpu','memory','io']}
   for phone,g in groups.items():
    try:row['phones'][phone]={'cpu':counters(g/'cpu.stat'),'memory_current':int((g/'memory.current').read_text()),'memory_peak':int((g/'memory.peak').read_text()),'memory_stat':counters(g/'memory.stat'),'memory_events':counters(g/'memory.events'),'host_available_bytes':mem['MemAvailable'],'monotonic':row['monotonic']}
    except Exception as e:row['phones'][phone]={'error':type(e).__name__}
   if pathlib.Path('/usr/bin/nvidia-smi').exists():
    try:row['gpu']=subprocess.check_output(['nvidia-smi','--query-gpu=utilization.gpu,utilization.memory,memory.used,power.draw','--format=csv,noheader,nounits'],text=True,timeout=3).strip()
    except Exception as e:row['gpu_error']=type(e).__name__
   # Shared Metal renderer lives outside phone cgroups. Host totals include it.
   row['render_helpers']=[]
   for p in pathlib.Path('/proc').glob('[0-9]*/comm'):
    try:
     if p.read_text().strip()=='mtlvk':
      q=p.parent;roll=(q/'smaps_rollup').read_text();pss=sum(int(l.split()[1]) for l in roll.splitlines() if l.startswith('Pss:'))*1024
      row['render_helpers'].append({'pid':q.name,'pss':pss,'stat':(q/'stat').read_text()})
    except (FileNotFoundError,ProcessLookupError,PermissionError):pass
   f.write(json.dumps(row)+'\n');f.flush();stop.wait(1)
async def one(phone,dest,barrier):
 b=Browser(phone=phone);out=dest/phone;start=time.time()
 async def dismiss(session):
  actions=[];deadline=time.monotonic()+20;seen=set()
  while time.monotonic()<deadline:
   for text in ['Aceitar todos os cookies','Ok']:
    if text in seen:continue
    selector='//button[normalize-space(.)="'+text+'"]'
    if await session.query_selector(selector,strategy='xpath'):
     try:
      action=await session.click(selector,strategy='xpath',timeout=15)
     except Exception as error:
      if ('click not sent' in str(error)
          or str(error)=='Selector is absent, disabled, hidden or ignored; input not sent'):
       actions.append({'label':text,'blocked_without_input':True})
       continue
      raise
     actions.append({'label':text,'action':action})
     seen.add(text)
     await asyncio.sleep(2)
   if len(seen)==2:break
   await asyncio.sleep(1)
  return actions
 async def ready(session):
  actions=await dismiss(session)
  try:
   await asyncio.wait_for(barrier.wait(),15)
   synchronized=True
  except (TimeoutError,asyncio.BrokenBarrierError):
   await barrier.abort()
   synchronized=False
  return {'parallel_product_start':time.time(),'synchronized':synchronized,'native_consent_actions':actions}
 try:
  await asyncio.wait_for(capture(b,'https://shopee.com.br/product/1123264385/23998363467',out,homepage='https://shopee.com.br/',homepage_seconds=15,homepage_callback=ready,page_callback=dismiss,response_url='*api/v4/pdp/get_rw*',expected_url='https://shopee.com.br/product/1123264385/23998363467*',timeout=90,settle_seconds=5),timeout=270)
 except Exception as e:
  await barrier.abort()
  print(json.dumps({'phone':phone,'error':type(e).__name__}),flush=True)
 # This flag checks data/capture mechanics; full success also needs DOM and image review.
 r={'phone':phone,'start':start,'end':time.time(),'valid':False}
 if (out/'manifest.json').exists():
  m=json.loads((out/'manifest.json').read_text());r.update(navigation_started=m.get('navigation_started'),capture_finished=m.get('finished_at'),status=m['status'],stage=m['stage'],error=m.get('error'),cleanup=m.get('tab_cleanup'),api_errors=[])
  for resp in m.get('responses',[]):
   raw=(out/resp['file']).read_bytes()
   if hashlib.sha256(raw).hexdigest()!=resp['sha256']:raise ValueError('checksum')
   try:d=json.loads(raw)
   except ValueError:continue
   item=(d.get('data') or {}).get('item') or {};r['api_errors'].append(d.get('error'))
   if resp['status']==200 and d.get('error') in (None,0) and str(item.get('item_id'))=='23998363467' and str(item.get('shop_id'))=='1123264385' and item.get('title') and item.get('currency')=='BRL' and item.get('price',0)>0:
    r.update(valid=m['status']=='captured' and m.get('document_url','').startswith('https://shopee.com.br/product/1123264385/23998363467') and (out/'screenshot.png').exists() and m.get('tab_cleanup',{}).get('status')=='closed',data_valid=True,item={k:item.get(k) for k in ['item_id','shop_id','title','price','currency']})
 (dest/(phone+'-result.json')).write_text(json.dumps(r,indent=2));print(json.dumps(r),flush=True);return r
async def main():
 count=int(sys.argv[1]);name=sys.argv[2];dest=ROOT/name;dest.mkdir(exist_ok=False)
 for metric in ROOT.glob('proxy-*.json'):
  (dest/('before-'+metric.name)).write_bytes(metric.read_bytes())
 phones=['bench-'+str(i+1) for i in range(count)];stop=threading.Event();thread=threading.Thread(target=sample,args=(stop,phones,dest),daemon=True);thread.start()
 try:
  await asyncio.sleep(2)
  barrier=asyncio.Barrier(count)
  results=await asyncio.gather(*(one(p,dest,barrier) for p in phones))
 finally:stop.set();thread.join(10)
 for metric in ROOT.glob('proxy-*.json'):
  (dest/('after-'+metric.name)).write_bytes(metric.read_bytes())
 rows=[json.loads(l) for l in (dest/'samples.jsonl').read_text().splitlines()]
 stats={}
 for p in phones:
  good=[x['phones'][p] for x in rows if 'error' not in x['phones'][p]]
  active=next(r for r in results if r['phone']==p)
  active_rows=[x['phones'][p] for x in rows if active['start']<=x['time']<=active['end'] and 'error' not in x['phones'][p]]
  stats[p]=summarize(active_rows if len(active_rows)>1 else good)
 dt=rows[-1]['monotonic']-rows[0]['monotonic'];first,last=rows[0]['host_cpu'],rows[-1]['host_cpu'];delta=[b-a for a,b in zip(first,last)]
 report={'name':name,'recipe_version':2,'count':count,'results':results,'resources':stats,'seconds':dt,'host_mean_busy_cores':(sum(delta[:8])-delta[3]-delta[4])/os.sysconf('SC_CLK_TCK')/dt,'host_peak_used_gib':max((r['host_memory']['MemTotal']-r['host_memory']['MemAvailable'])/2**30 for r in rows),'sample_count':len(rows)}
 (dest/'summary.json').write_text(json.dumps(report,indent=2));print(json.dumps({k:v for k,v in report.items() if k not in ['results','resources']}),flush=True)
if __name__ == '__main__':
 asyncio.run(main())
