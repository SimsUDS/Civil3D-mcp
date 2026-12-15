"""What changed between two drafts of one sheet: python diff_jobs.py <old report> <new report>"""
import json,sys
a,b=[json.load(open(f)) for f in sys.argv[1:3]]
k=lambda p:(p['dev'],p['block'],tuple(round(v,1) for v in p['pos']),round(p['rot']),p['layer'])
A,B={k(p) for p in a['placements']},{k(p) for p in b['placements']}
print('blocks -',sorted(A-B,key=str)); print('blocks +',sorted(B-A,key=str))
t=lambda p:(p['text'],tuple(round(v) for v in p['pos']))
A,B={t(p) for p in a['texts']},{t(p) for p in b['texts']}; print('texts -',len(A-B),sorted(A-B)[:12],'\ntexts +',sorted(B-A)[:12])
for e in sorted(set(a['edges'])|set(b['edges'])):
  x,y=a['edges'].get(e),b['edges'].get(e)
  r=lambda g:[[round(c,1) for c in q] for q in g or []]
  if r(x)!=r(y): print(e,r(x),'\n    ->',r(y))
