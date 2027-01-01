import json,pathlib,statistics,sys,datetime as dt,math,hashlib
from html.parser import HTMLParser
class BodyText(HTMLParser):
 def __init__(self):super().__init__();self.skip=0;self.parts=[]
 def handle_starttag(self,tag,attrs):
  if tag in ("head","script","style"):self.skip+=1
 def handle_endtag(self,tag):
  if tag in ("head","script","style"):self.skip=max(0,self.skip-1)
 def handle_data(self,data):
  if not self.skip:self.parts.append(data)
def full_product(result,directory):
 # Candidate qualification only; native screenshots still require visual review.
 if not result["valid"]:return False
 html=directory/"page.html"
 if not html.exists():return False
 text=BodyText();text.feed(html.read_text());body=" ".join(text.parts)
 return "espelho penteadeira maquiagem bancada 60x50 base 50cm" in body and ("346,75" in body or "365,00" in body)

base=pathlib.Path(sys.argv[1]);rows=[]
for file in sorted(base.glob('*/summary.json')):
 d=json.loads(file.read_text());samples=[json.loads(l) for l in (file.parent/'samples.jsonl').read_text().splitlines()]
 cpu=[]
 for a,b in zip(samples,samples[1:]):
  x=[y-x for x,y in zip(a['host_cpu'],b['host_cpu'])]
  cpu.append((sum(x[:8])-x[3]-x[4])/100/(b['monotonic']-a['monotonic']))
 total=0
 for after in file.parent.glob('after-proxy-*.json'):
  before=file.parent/after.name.replace('after-','before-');a=json.loads(after.read_text());b=json.loads(before.read_text()) if before.exists() else {}
  total+=sum(max(0,a.get(k,0)-b.get(k,0)) for k in ['up','down'])
 gpu=[]
 for s in samples:
  if 'gpu' in s:
   try:gpu.append([float(v.strip()) for v in s['gpu'].split(',')])
   except ValueError:pass
 active_results=[r for r in d['results'] if r.get('navigation_started')]
 overlap=max(0,min(r['end'] for r in active_results)-max(r['navigation_started'] for r in active_results)) if active_results else 0
 ok=[r for r in d['results'] if full_product(r,file.parent/r['phone'])]
 record=dict(name=d['name'],recipe_version=d.get('recipe_version',1),phones=d['count'],valid=len(ok),capture_valid=sum(r['valid'] for r in d['results']),json_valid=sum(r.get('data_valid',False) for r in d['results']),seconds=d['seconds'],cpu_mean=d['host_mean_busy_cores'],cpu_p95=sorted(cpu)[min(len(cpu)-1,math.ceil(.95*len(cpu))-1)] if cpu else None,host_peak_gib=d['host_peak_used_gib'],proxy_mb=total/1e6,product_attempts=len(active_results),all_product_overlap_seconds=overlap,latency_median=statistics.median(r['end']-r['start'] for r in ok) if ok else None,gpu_mean_percent=statistics.mean(r[0] for r in gpu) if gpu else None,gpu_peak_vram_mib=max(r[2] for r in gpu) if gpu else None,oom_kills=sum(v['memory_event_deltas'].get('oom_kill',0) for v in d['resources'].values()),phone_peak_gib=[round(v['peak_sampled_memory_bytes']/2**30,2) for v in d['resources'].values()],phone_cpu_mean=[round(v['average_cpu_cores'],2) for v in d['resources'].values()])
 record['qualified_phones']=[r['phone'] for r in ok]
 record['qualified_screenshots']={r['phone']:hashlib.sha256((file.parent/r['phone']/'screenshot.png').read_bytes()).hexdigest() for r in ok}
 records=[r for r in ok if r.get('navigation_started')]
 record['successful_product_overlap_seconds']=max(0,min(r['end'] for r in records)-max(r['navigation_started'] for r in records)) if len(records)>=3 else None
 window=[s for s in samples if active_results and max(r['navigation_started'] for r in active_results)<=s['time']<=min(r['end'] for r in active_results)]
 record['product_window_cpu_mean']=None
 record['product_window_seconds']=0
 if len(active_results)==d['count'] and len(window)>=2:
  a,b=window[0],window[-1];x=[y-x for x,y in zip(a['host_cpu'],b['host_cpu'])];seconds=b['monotonic']-a['monotonic']
  record['product_window_cpu_mean']=(sum(x[:8])-x[3]-x[4])/100/seconds
  record['product_window_seconds']=seconds
 record['maximum_sample_gap_seconds']=max(b['monotonic']-a['monotonic'] for a,b in zip(samples,samples[1:]))
 rows.append(record)
out=base.parent/(base.name+'-analysis.json');out.write_text(json.dumps(rows,indent=2)+'\n')
for r in rows:print(json.dumps(r))
