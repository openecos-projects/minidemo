#!/usr/bin/env python3
"""Extract modular sum contracts from the actual proven SMT, not source fragments.

This discharges combinational compression edges only. Sequential composition,
Booth recoding and ISA connections remain separate obligations.
"""
from collections import Counter
from functools import lru_cache
import hashlib
import json
from pathlib import Path
import re
import subprocess
import sys

ROOT=Path(__file__).resolve().parents[3]
BASE=ROOT/'build/rv32_core/formal_booth_math'
OUT=ROOT/'build/rv32_core/formal_booth_conservation'
MOD=1<<64
PREFIX='|rv32_booth_wallace'


def sha(path):return hashlib.sha256(Path(path).read_bytes()).hexdigest()


def parse(text):
    # SMT-LIB quoted identifiers may contain spaces, but comments cannot.
    tokens=re.findall(r'\|[^|]*\||\(|\)|[^\s()]+',text.split(' ; ',1)[0])
    pos=0
    def expr():
        nonlocal pos
        t=tokens[pos];pos+=1
        if t!='(':
            assert t!=')';return t
        xs=[]
        while tokens[pos]!=')':xs.append(expr())
        pos+=1
        return tuple(xs)
    value=expr();assert pos==len(tokens)
    return value


class SMT:
    def __init__(self,text):
        self.defs={};self.sorts={}
        # Yosys's scalar/node definitions are each on a single line. Its
        # aggregate init/transition definitions are multiline and unnecessary.
        for line in text.splitlines():
            if line.startswith('(define-fun ') and '((state ' in line and ') ;' in line:
                d=parse(line)
            elif line.startswith('(define-fun ') and '((state ' in line and line.endswith(')'):
                d=parse(line)
            else:continue
            assert len(d)==5 and d[0]=='define-fun',line
            assert d[2]==(('state',PREFIX+'_s|'),) or not d[1].startswith(PREFIX)
            if d[1].startswith(PREFIX):
                self.defs[d[1]]=d[4];self.sorts[d[1]]=d[3]
        self.leaves={}

    @lru_cache(maxsize=None)
    def canonical(self,expr):
        if not isinstance(expr,tuple):return expr
        # Flatten concatenation so Yosys's packed zero padding has one form.
        if expr[0]=='concat':
            parts=[]
            for e in expr[1:]:
                c=self.canonical(e)
                parts.extend(c[1:] if isinstance(c,tuple) and c[0]=='concat' else [c])
            merged=[]
            for e in parts:
                if merged and isinstance(e,str) and e.startswith('#b') and isinstance(merged[-1],str) and merged[-1].startswith('#b'):
                    merged[-1]+=e[2:]
                else:merged.append(e)
            return tuple(['concat',*merged]) if len(merged)>1 else merged[0]
        return tuple(self.canonical(x) for x in expr)

    def signal(self,name):
        fn=PREFIX+'_n '+name+'|'
        sort=self.sorts[fn];assert sort[:2]==('_','BitVec')
        width=int(sort[2]);assert 0<width<=64
        body=self.defs[fn]
        if width<64:body=('concat','#b'+'0'*(64-width),body)
        return self.canonical(body)

    def register(self,names):
        for name in names:
            expr=self.signal(name)
            self.leaves.setdefault(expr,name)

    def poly(self,expr):
        expr=self.canonical(expr)
        if expr in self.leaves:return Counter({self.leaves[expr]:1})
        if expr=='#b'+'0'*64:return Counter()
        assert isinstance(expr,tuple),expr
        if len(expr)==2 and expr[1]=='state' and expr[0] in self.defs:
            assert self.sorts[expr[0]]==('_','BitVec','64'),(expr,self.sorts[expr[0]])
            return self.poly(self.defs[expr[0]])
        assert expr[0]=='bvadd' and len(expr)==3,expr
        return self.poly(expr[1])+self.poly(expr[2])

    def equalities(self):
        result=[]
        for fn,body in self.defs.items():
            if not re.fullmatch(re.escape(PREFIX)+r'_a \d+\|',fn):continue
            assert body[0]=='or' and len(body)==3 and body[2]==('not','true'),(fn,body)
            relation=body[1]
            if relation=='true':
                result.append((fn,Counter()));continue
            assert relation[1]=='state' and self.sorts[relation[0]]=='Bool'
            eq=self.defs[relation[0]]
            assert eq[0]=='=' and len(eq)==3,(fn,eq)
            lhs,rhs=self.poly(eq[1]),self.poly(eq[2])
            lhs.subtract(rhs)
            result.append((fn,Counter({n:c%MOD for n,c in lhs.items() if c%MOD})))
        return result


def stage_contracts(index):
    if index==1:
        ins,outs,groups,aliases='rows', 'level1',6,[]
    elif index==2:
        ins,outs,groups,aliases='level1','level2',4,[]
    elif index==3:
        ins,outs,groups,aliases='stage1','level3',2,[('level3[4]','stage1[6]'),('level3[5]','stage1[7]')]
    elif index==4:
        ins,outs,groups,aliases='level3','level4',2,[]
    elif index==5:
        ins,outs,groups,aliases='level4','level5',1,[('level5[2]','level4[3]')]
    else:
        assert index==6
        ins,outs,groups,aliases='level5','level6',1,[]
    equations=[([f'{outs}[{2*k}]',f'{outs}[{2*k+1}]'],[f'{ins}[{3*k+j}]' for j in range(3)]) for k in range(groups)]
    return equations,aliases


def extract(index,text):
    smt=SMT(text);equations,aliases=stage_contracts(index)
    all_names=[n for eq in equations for side in eq for n in side]+[n for pair in aliases for n in pair]
    smt.register(all_names)
    for dest,src in aliases:assert smt.signal(dest)==smt.signal(src),(dest,src)
    actual=smt.equalities();expected=[]
    for lhs,rhs in equations:
        p=Counter(smt.leaves[smt.signal(n)] for n in lhs)
        p.subtract(smt.leaves[smt.signal(n)] for n in rhs)
        expected.append(Counter({n:c%MOD for n,c in p.items() if c%MOD}))
    remaining=[p for _,p in actual if p]
    for p in expected:
        assert p in remaining,(index,p,remaining)
        remaining.remove(p)
    assert not remaining
    # The zero-polynomial assertions are alias facts optimized to true. The
    # complete pass-through wiring is checked above, including duplicates
    # Yosys merges into a single assertion.
    assert len(actual)==len(equations)+(1 if aliases else 0)
    combined=Counter()
    for lhs,rhs in equations+[( [a],[b]) for a,b in aliases]:
        combined.update(lhs);combined.subtract(rhs)
    expected_nodes={n for lhs,rhs in equations for n in lhs+rhs}|{n for p in aliases for n in p}
    assert set(combined)==expected_nodes
    assert all(c in (-1,1) for c in combined.values()),combined
    return dict(stage=index,model_sha256=hashlib.sha256(text.encode()).hexdigest(),
                properties=[fn for fn,_ in actual],equations=equations,aliases=aliases,
                conserved_sum=dict(sorted(combined.items())))


def extract_final(text):
    smt=SMT(text);smt.register(['product','sum_row','carry_row'])
    actual=smt.equalities()
    expected=Counter({smt.leaves[smt.signal('product')]:1})
    expected.subtract(smt.leaves[smt.signal(n)] for n in ['sum_row','carry_row'])
    expected=Counter({n:c%MOD for n,c in expected.items() if c%MOD})
    assert len(actual)==1 and actual[0][1]==expected,actual
    return dict(model_sha256=hashlib.sha256(text.encode()).hexdigest(),
                property=actual[0][0],equation=dict(expected))


def main():
    subprocess.run([sys.executable,str(Path(__file__).with_name('booth_audit.py'))],cwd=ROOT,check=True)
    report=json.loads((BASE/'results.json').read_text());stages=[];negative=[]
    for k in range(1,7):
        path=BASE/f'compress{k}/model/design_smt2.smt2';text=path.read_text()
        row=next(r for r in report['checks'] if r['name']==f'compress{k}')
        assert row['status']=='PASS' and sha(path)==row['model_sha256']
        stage=extract(k,text);stages.append(stage)
        # Corrupt a proven property's enable; even if its equation remains
        # present, it must no longer be accepted as an unconditional premise.
        fn=stage['properties'][-1]
        line=next(l for l in text.splitlines() if l.startswith('(define-fun '+fn+' '))
        assert '(not true)' in line
        broken=text.replace(line,line.replace('(not true)','(not false)'))
        try:extract(k,broken)
        except AssertionError:negative.append(f'stage{k}_disabled_assertion')
        else:raise AssertionError('accepted disabled premise')
    path=BASE/'final/model/design_smt2.smt2';text=path.read_text()
    row=next(r for r in report['checks'] if r['name']=='final')
    assert row['status']=='PASS' and sha(path)==row['model_sha256']
    final=extract_final(text)
    # Replace addition by xor in the claimed lemma. The original AST and width
    # must be checked: checking only the assertion count would miss this.
    addition=next(line for line in text.splitlines()
                  if line.startswith('(define-fun '+PREFIX) and '; $add$' in line
                  and 'formal_booth_math/final.sv:134' in line)
    broken=text.replace(addition,addition.replace('(bvadd ', '(bvxor ',1))
    assert broken!=text
    try:extract_final(broken)
    except AssertionError:negative.append('final_xor_instead_of_sum')
    else:raise AssertionError('accepted a non-additive final contract')
    # The theorem consists of six independent stage conservation equations;
    # adding them across stage1 requires a temporal contract, which is not
    # silently assumed here.
    result=dict(status='PASS',stages=stages,final=final,negative_controls=negative,
                source_sha256=sha(Path(__file__)),component_sha256=sha(BASE/'results.json'),
                scope='Actual SMT clauses certify all 16 compressor groups, three alias edges and the final sum modulo 2^64; stage sum conservation follows by exact coefficient addition.',
                full_core_m_closed=False,pending='Compose across pipeline registers and connect corrected Booth rows to the product and architectural retirement.')
    OUT.mkdir(parents=True,exist_ok=True)
    (OUT/'results.json').write_text(json.dumps(result,indent=2)+'\n')
    print('BOOTH_CONSERVATION_PASS stages=6 groups=16 aliases=3 final=1 rejected_corruptions=7')


if __name__=='__main__':main()
