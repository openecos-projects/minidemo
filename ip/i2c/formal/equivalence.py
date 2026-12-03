#!/usr/bin/env python3
"""Sequential equivalence against the untouched ECOS source, all APB/pin inputs."""
from pathlib import Path
import json,sys
sys.path.insert(0,str(Path(__file__).resolve().parents[1]/'eval'))
from common import ROOT,IP,flags,sources,top,snapshot,run,tool,sha


def main():
    out=ROOT/'build/i2c/equivalence';out.mkdir(parents=True,exist_ok=True)
    before={v:snapshot(v) for v in ['original','optimized']}
    commands=[]
    for variant,label in [('original','gold'),('optimized','gate')]:
        commands+=['read_verilog -sv -DSYNTHESIS '+' '.join(flags(variant)+list(map(str,sources(variant)))),
            f'hierarchy -check -top {top(variant)}','proc','flatten','opt','async2sync','opt',
            f'rename {top(variant)} {label}',f'design -stash {label}']
    commands+=['design -reset','design -copy-from gold -as gold gold','design -copy-from gate -as gate gate',
               'equiv_make gold gate equiv','hierarchy -top equiv','equiv_simple -undef -seq 4',
               'equiv_induct -undef -seq 8','equiv_status -assert']
    script=out/'equiv.ys';script.write_text('\n'.join(commands)+'\n')
    log=run([tool('yosys'),'-Q','-T','-s',script],out/'equiv.log',timeout=300)
    assert 'Equivalence successfully proven!' in log
    assert before=={v:snapshot(v) for v in before}
    (out/'results.json').write_text(json.dumps({'result':'PASS','sources':before,
        'runner_inputs':{str(p.relative_to(ROOT)):sha(p) for p in [Path(__file__).resolve(),IP/'eval/common.py']},
        'script_sha256':sha(script),'log_sha256':sha(out/'equiv.log'),
        'scope':'Sequential equivalence after async2sync; all synchronous sampled APB and pin inputs. Subcycle reset behavior separately simulated.'},indent=2)+'\n')
    print('I2C_EQUIVALENCE_PASS')


if __name__=='__main__':main()
