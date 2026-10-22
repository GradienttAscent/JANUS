"""Frozen controlled retrieval experiment; no real-world retrieval claim."""
from __future__ import annotations
import csv, json, math, random
from pathlib import Path
from typing import Any
import torch
from torch import nn
from experiments.conference.ml_extension.janus_hard.run import SEEDS, _janus, _matrix, _targets, build_dataset
from experiments.conference.ml_extension.model import CompatibilityMLP

ROOT = Path(__file__).resolve().parent

def _tokens(text: str) -> list[str]: return [x.lower() for x in ''.join(c if c.isalnum() else ' ' for c in text).split()]
def _bm25(query: str, doc: str, corpus: list[str]) -> float:
    q, d = _tokens(query), _tokens(doc); avg = sum(len(_tokens(x)) for x in corpus) / len(corpus); score = 0.0
    for term in set(q):
        df = sum(term in _tokens(x) for x in corpus); tf = d.count(term); idf = math.log(1 + (len(corpus)-df+.5)/(df+.5))
        score += idf * tf * 2.2 / (tf + 1.2 * (.25 + .75 * len(d) / avg))
    return score

def build_groups() -> list[dict[str, Any]]:
    """One frozen candidate pool per API family/variant; candidates are deduplicated by ID."""
    rows = build_dataset()
    groups = []
    for split in ("train", "validation", "test"):
        subset = [r for r in rows if r["split"] == split]
        for template in sorted({r["template"] for r in subset}):
            for variant in range(5):
                candidates = [r.copy() for r in subset if r["template"] == template and r["id"].endswith(f"-{variant}")]
                query = f"{template} api migration compatible historical usage variant {variant}"
                docs = [f"{c['symbol']} {c['target']} {c['usage']} {c['family']} migration" for c in candidates]
                for c, doc in zip(candidates, docs): c["bm25"] = _bm25(query, doc, docs)
                groups.append({"id": f"{split}-{template}-{variant}", "split": split, "template": template, "query": query, "candidates": candidates})
    assert len({c["id"] for g in groups for c in g["candidates"]}) == sum(len(g["candidates"]) for g in groups)
    return groups

def _risk_metrics(groups: list[dict[str, Any]], scores: dict[str, float], k: int = 3) -> dict[str, Any]:
    hits = bad = total_slots = rr = dcg = idcg = 0
    for group in groups:
        ranked = sorted(group["candidates"], key=lambda c: scores[c["id"]], reverse=True)[:k]
        hits += any(c["label"] == "compatible" for c in ranked); bad += sum(c["label"] == "incompatible" for c in ranked); total_slots += len(ranked)
        first = next((i + 1 for i,c in enumerate(ranked) if c["label"] == "compatible"), None); rr += 1/first if first else 0
        dcg += sum((c["label"] == "compatible") / math.log2(i+2) for i,c in enumerate(ranked)); ideal = min(k, sum(c["label"] == "compatible" for c in group["candidates"])); idcg += sum(1/math.log2(i+2) for i in range(ideal))
    n=len(groups); return {"queries":n,"K":k,"compatible_recall_at_k":hits/n,"incompatible_at_k":bad/total_slots,"MRR_compatible":rr/n,"nDCG_at_k":dcg/idcg,"compatible_query_hits":hits,"incompatible_slots":bad,"retrieved_slots":total_slots}

def _classification(rows: list[dict[str,Any]], probabilities: list[float]) -> dict[str,int|float]:
    tp=sum(r["label"]=="incompatible" and p>=.5 for r,p in zip(rows,probabilities)); fp=sum(r["label"]=="compatible" and p>=.5 for r,p in zip(rows,probabilities)); tn=sum(r["label"]=="compatible" and p<.5 for r,p in zip(rows,probabilities)); fn=sum(r["label"]=="incompatible" and p<.5 for r,p in zip(rows,probabilities)); pre=tp/(tp+fp) if tp+fp else 0; rec=tp/(tp+fn) if tp+fn else 0
    return {"TP":tp,"FP":fp,"TN":tn,"FN":fn,"f1_incompatible":2*pre*rec/(pre+rec) if pre+rec else 0}

def _train(train: list[dict[str,Any]], valid: list[dict[str,Any]], seed:int, neural:bool, structural:bool=True) -> tuple[nn.Module,torch.Tensor,list[dict[str,float]]]:
    random.seed(seed); torch.manual_seed(seed); torch.use_deterministic_algorithms(True)
    tx=torch.cat((_matrix(train),torch.tensor([[r["bm25"]] for r in train])),1); vx=torch.cat((_matrix(valid),torch.tensor([[r["bm25"]] for r in valid])),1)
    if not structural: tx[:,:18]=0; vx[:,:18]=0
    mean,scale=tx.mean(0),tx.std(0,unbiased=False).clamp_min(1); tx=(tx-mean)/scale; vx=(vx-mean)/scale
    model=CompatibilityMLP(tx.shape[1]) if neural else nn.Linear(tx.shape[1],1); opt=torch.optim.AdamW(model.parameters(),lr=.01,weight_decay=.0001); loss_fn=nn.BCEWithLogitsLoss(); best=1e9; stale=0; state=None; curve=[]
    for epoch in range(1,201):
        model.train();opt.zero_grad(); logits=model(tx).squeeze(-1); loss=loss_fn(logits,_targets(train)); loss.backward();opt.step();model.eval()
        with torch.no_grad(): value=float(loss_fn(model(vx).squeeze(-1),_targets(valid)))
        curve.append({"epoch":epoch,"train_loss":float(loss.detach()),"validation_loss":value})
        if value<best-1e-6: best=value;stale=0;state={k:v.detach().clone() for k,v in model.state_dict().items()}
        else: stale+=1
        if stale==25: break
    model.load_state_dict(state);return model,torch.stack((mean,scale)),curve

def _scores(model:nn.Module,norm:torch.Tensor,rows:list[dict[str,Any]],structural:bool) -> tuple[dict[str,float],list[float]]:
    x=torch.cat((_matrix(rows),torch.tensor([[r["bm25"]] for r in rows])),1)
    if not structural:x[:,:18]=0
    with torch.no_grad(): p=torch.sigmoid(model((x-norm[0])/norm[1]).squeeze(-1)).tolist()
    # Fixed pre-test fusion: relevance minus predicted incompatibility.
    return {r["id"]:r["bm25"]-p[i] for i,r in enumerate(rows)},p

def run(output:Path=ROOT)->dict[str,Any]:
    output.mkdir(parents=True,exist_ok=True); groups=build_groups(); flat={s:[c for g in groups if g["split"]==s for c in g["candidates"]] for s in ("train","validation","test")}; test_groups=[g for g in groups if g["split"]=="test"]
    (output/"split_manifest.json").write_text(json.dumps(groups,indent=2)+"\n",encoding="utf-8")
    bm={r["id"]:r["bm25"] for r in flat["test"]}; janus={r["id"]:_janus(r) for r in flat["test"]}; static={r["id"]:(r["bm25"] if janus[r["id"]]!="incompatible" else -1e9) for r in flat["test"]}
    methods={"bm25":{"retrieval":_risk_metrics(test_groups,bm)},"bm25_static_janus":{"retrieval":_risk_metrics(test_groups,static),"risk_coverage":{"resolved_N":sum(x!="abstain" for x in janus.values()),"N":len(janus)}}}; curves=[]
    for name,neural,structural in (("logistic_fusion",False,True),("neural_fusion",True,True),("neural_no_structural",True,False)):
        seed_metrics={}
        for seed in SEEDS:
            model,norm,curve=_train(flat["train"],flat["validation"],seed,neural,structural); scores,p=_scores(model,norm,flat["test"],structural); seed_metrics[str(seed)]={"retrieval":_risk_metrics(test_groups,scores),"classification":_classification(flat["test"],p)};curves.extend({"method":name,"seed":seed,**x} for x in curve)
            if name=="neural_fusion":torch.save({"model_state":model.state_dict(),"normalizer":norm,"seed":seed},output/f"neural_seed_{seed}.pt")
        methods[name]={"per_seed":seed_metrics,"mean":{key:sum(v["retrieval"][key] for v in seed_metrics.values())/len(SEEDS) for key in ("compatible_recall_at_k","incompatible_at_k","MRR_compatible","nDCG_at_k")}}
    report={"study":"CONTROLLED SYNTHETIC RETRIEVAL EXPERIMENT","command":"python -m experiments.conference.ml_extension.compatibility_retrieval.run","policy":"Identical frozen pools. JANUS/static and ML receive exposed target source, historical call, lineage evidence, and BM25. ML uses derived AST/signature/lineage features plus BM25; no labels, JANUS outcome, hidden target, or reference specification is an inference feature. Static removes only JANUS-incompatible candidates; abstentions remain.","splits":{s:{"candidates":len(flat[s]),"queries":sum(g["split"]==s for g in groups),"templates":sorted({g["template"] for g in groups if g["split"]==s})} for s in flat},"seeds":list(SEEDS),"methods":methods}
    (output/"metrics.json").write_text(json.dumps(report,indent=2)+"\n",encoding="utf-8")
    with (output/"learning_curves.csv").open("w",newline="",encoding="utf-8") as f: w=csv.DictWriter(f,fieldnames=["method","seed","epoch","train_loss","validation_loss"]);w.writeheader();w.writerows(curves)
    return report
if __name__=="__main__":print(json.dumps(run(),indent=2))
