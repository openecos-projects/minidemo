"""Convert conditional SDF arcs to explicit min/max envelopes for Icarus.

Icarus silently skips COND IOPATHs. Every condition is instead included in
the matching unconditional pin-to-pin delay envelope. No timing arc is lost.
The resulting simulation is an envelope experiment, not conditional SDF signoff.
"""
import re

def convert(text):
    tokens=iter(re.findall(r'"(?:[^"\\]|\\.)*"|\(|\)|[^\s()]+',text))
    def parse():
        tree=[]
        for token in tokens:
            if token=='(':tree.append(parse())
            elif token==')':return tree
            else:tree.append(token)
        return tree
    root=parse();stats={'conditioned_arcs':0,'pin_arcs':0,'expanded_envelopes':0,'timing_checks_delegated_to_sta':0}
    def key(arc):return repr(arc[1:3])
    def bounds(d):
        assert len(d)==1,d
        v=[float(x) for x in d[0].split(':') if x]
        assert v,d
        return min(v),max(v)
    def walk(node):
        if not isinstance(node,list) or not node:return
        if node[0]=='CELL':
            for x in node[1:]:
                if isinstance(x,list) and x[0]=='TIMINGCHECK':
                    stats['timing_checks_delegated_to_sta']+=len(x)-1
            node[:]=[x for x in node if not (isinstance(x,list) and x[0]=='TIMINGCHECK')]
        if node[0]=='ABSOLUTE':
            groups={};rest=[]
            for arc in node[1:]:
                if arc[0] in ['COND','CONDELSE']:
                    arc=arc[-1];assert arc[0]=='IOPATH',arc
                    stats['conditioned_arcs']+=1
                if arc[0]=='IOPATH':groups.setdefault(key(arc),[]).append(arc)
                else:rest.append(arc)
            for arcs in groups.values():
                base=arcs[0];assert all(len(x)==len(base) for x in arcs)
                merged=base[:3]
                for i in range(3,len(base)):
                    lo=min(bounds(x[i])[0] for x in arcs)
                    hi=max(bounds(x[i])[1] for x in arcs)
                    if (lo,hi)!=bounds(base[i]):stats['expanded_envelopes']+=1
                    merged.append([f'{lo:.6f}::{hi:.6f}'])
                rest.append(merged);stats['pin_arcs']+=1
            node[:]=['ABSOLUTE',*rest]
        else:
            for x in node:walk(x)
    walk(root)
    def render(n):return '('+' '.join(render(x) if isinstance(x,list) else x for x in n)+')'
    return '\n'.join(render(x) for x in root)+'\n',stats
