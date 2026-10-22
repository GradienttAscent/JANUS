"""Controlled historical retrieval ablation; not a V3 or real-world evaluation."""
from __future__ import annotations
import csv, subprocess, tempfile
from pathlib import Path
from janus.evolution.git_miner import GitRepository
from janus.structural.git_lineage import mine_structural_edges
from janus.structural.composition import compose_case
from experiments.conference.e3_baselines.baselines import GitBaselineContext, run_baseline_b2
from experiments.conference.e3_baselines.schema import NormalizedCase

OUT=Path(__file__).with_name("historical_retrieval_ablation"); OUT.mkdir(exist_ok=True)
ORACLE=[("compatible","api.py","public","public(1)","MATCH","compatible"),("incompatible","api.py","public","public(1, 2)","MATCH","incompatible"),("unresolved","unknown.py","unknown","unknown(1)","UNRESOLVED","abstain")]
def main():
 p=Path(tempfile.mkdtemp()); r=p/'repo'; r.mkdir(); g=lambda *a:subprocess.run(['git','-C',str(r),*a],check=True,capture_output=True,text=True)
 g('init','--quiet');g('config','user.email','x@y.z');g('config','user.name','x')
 (r/'api.py').write_text('def public(x, y=0):\n return x+y\n');(r/'unknown.py').write_text('def unknown(x):\n return x\n');(r/'calls.py').write_text('from api import public\nfrom unknown import unknown\npublic(1)\npublic(1, 2)\nunknown(1)\n');(r/'m.py').write_text('x=1\n');g('add','.');g('commit','--quiet','-m','old');h=g('rev-parse','HEAD').stdout.strip()
 (r/'impl.py').write_text('def implementation(x):\n return x\n');(r/'middle.py').write_text('from impl import implementation as forwarded\n');(r/'api.py').write_text('from middle import forwarded as public\n');g('mv','unknown.py','unknown_new.py');(r/'unknown_new.py').write_text('def replacement(x):\n return x\n');g('mv','m.py','n.py');g('add','.');g('commit','--quiet','-m','new');t=g('rev-parse','HEAD').stdout.strip()
 mined,_=mine_structural_edges(GitRepository(r),t,usage_limit=8); rows=[]
 for cid,path,symbol,call,gi,gc in ORACLE:
  assert call.split('(')[0] == symbol
  edge=next(x for x in mined if x['old_path']==path and x['old_symbol']==symbol)
  case={**edge,'historical_usages':[{'snippet':call,'callee':symbol}]}; j=compose_case(case); n=NormalizedCase(cid,'repo',h,t,path,symbol,'','','',case['historical_usages'][0]); b=run_baseline_b2(n,GitBaselineContext(p))
  for method,identity,compat,action in [('A_RAW','UNRESOLVED','abstain','RETAIN'),('B_STATIC','UNRESOLVED','abstain','RETAIN'),('C_B2','MATCH' if b.mapped_target_path else 'UNRESOLVED',b.compatibility_status,'RETAIN' if b.compatibility_status!='incompatible' else 'REMOVE'),('D_JANUS','MATCH' if j['lineage_mapping']=='success' else 'UNRESOLVED',j['static_after_lineage'],'RETAIN' if j['static_after_lineage']!='incompatible' else 'REMOVE')]: rows.append([cid,gi,gc,method,identity,compat,action,identity==gi])
 with (OUT/'comparison.csv').open('w',newline='') as f:w=csv.writer(f);w.writerow(['case_id','ground_truth_identity','ground_truth_compatibility','method','predicted_identity','compatibility_decision','retrieval_action','correct_identity']);w.writerows(rows)
 summary=[]
 for method in ('A_RAW','B_STATIC','C_B2','D_JANUS'):
  group=[x for x in rows if x[3]==method]; summary.append(f"| {method} | {sum(x[7] for x in group)}/3 | {sum(x[6]=='RETAIN' and x[2]=='compatible' for x in group)}/1 | {sum(x[6]=='RETAIN' and x[2]=='incompatible' for x in group)}/1 | {sum(x[5]=='abstain' for x in group)}/3 |")
 (OUT/'RESULTS.md').write_text("# Controlled Historical Retrieval Ablation\n\nSynthetic controlled evidence only; not V3, a SOTA comparison, or real-world generalization.\n\n| Method | Correct identity | Compatible retained | Incompatible retained | Abstained |\n|---|---:|---:|---:|---:|\n"+'\n'.join(summary)+"\n\nReproduce: `PYTHONPATH=. py -m experiments.conference.historical_retrieval_ablation`\n")
 print('wrote',OUT/'comparison.csv');[print(*x,sep=' | ') for x in rows]
if __name__=='__main__':main()
