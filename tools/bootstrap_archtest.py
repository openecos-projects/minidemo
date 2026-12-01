#!/usr/bin/env python3
"""Install pinned ACT4 dependencies under build/ on Linux x86-64.

Requires git, curl, tar, a host C/C++ toolchain, and Python 3. All vendor test
sources stay unchanged. Binary archives and Ruby gems are SHA256 checked.
"""
import concurrent.futures
import hashlib
import json
import os
from pathlib import Path
import re
import subprocess

ROOT=Path(__file__).resolve().parents[1]
LOCK=json.loads((ROOT/'tools/archtest_tools.json').read_text())
SRC=ROOT/'build/tools-src/riscv-arch-test'


def run(*args,env=None,cwd=ROOT):
    subprocess.run(list(map(str,args)),cwd=cwd,env=env,check=True)


def sha(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def download(url,path,digest=None):
    path.parent.mkdir(parents=True,exist_ok=True)
    if path.exists() and digest and sha(path)==digest:return
    part=path.with_name(path.name+'.part')
    run('curl','-fsSL','--connect-timeout','15','--max-time','180','--retry','3',url,'-o',part)
    if digest:assert sha(part)==digest, f'checksum mismatch: {url}'
    part.replace(path)


def main():
    binaries={'sail':'bin/sail_riscv_sim','gcc':'bin/riscv-none-elf-gcc','mise':'bin/mise','uv':'uv'}
    for item in LOCK['downloads']:
        archive=ROOT/item['file'];target=ROOT/item['destination']
        download(item['url'],archive,item['sha256'])
        if not (target/binaries[item['name']]).exists():
            target.mkdir(parents=True,exist_ok=True)
            run('tar','-xf',archive,'--strip-components='+str(item['strip_components']),'-C',target)
        print('TOOL_ARCHIVE_SHA256_PASS',item['name'],flush=True)
    if not (SRC/'.git').exists():
        SRC.parent.mkdir(parents=True,exist_ok=True)
        run('git','clone','https://github.com/riscv/riscv-arch-test.git',SRC)
    revision=subprocess.check_output(['git','rev-parse','HEAD'],cwd=SRC,text=True).strip()
    if revision!=LOCK['act_revision']:
        assert not subprocess.check_output(['git','status','--porcelain'],cwd=SRC,text=True).strip(), 'ACT checkout modified'
        run('git','fetch','origin',LOCK['act_revision'],cwd=SRC)
        run('git','checkout','--detach',LOCK['act_revision'],cwd=SRC)
    env=os.environ.copy()
    env.update(MISE_DATA_DIR=str(ROOT/'build/mise-data'),MISE_CACHE_DIR=str(ROOT/'build/mise-cache'),
               MISE_CONFIG_DIR=str(ROOT/'build/mise-config'),MISE_RUBY_COMPILE='false')
    ruby=ROOT/f'build/mise-data/installs/ruby/{LOCK["ruby"]}/bin'
    if not (ruby/'ruby').exists():run(ROOT/'build/mise-tools/bin/mise','install','ruby@'+LOCK['ruby'],env=env)
    env.update(GEM_HOME=str(ROOT/'build/ruby-gems'),GEM_PATH=str(ROOT/'build/ruby-gems'),
               BUNDLE_PATH=str(ROOT/'build/act-bundle'),BUNDLE_CACHE_PATH=str(ROOT/'build/act-gem-cache'),
               XDG_CACHE_HOME=str(ROOT/'build/xdg-cache'),XDG_DATA_HOME=str(ROOT/'build/xdg-data'),
               UV_CACHE_DIR=str(ROOT/'build/uv-cache'),UV_HTTP_TIMEOUT='30')
    env['PATH']=os.pathsep.join(map(str,[ROOT/'build/act-tools/bin',ruby,ROOT/'build/ruby-gems/bin',
                                      ROOT/'build/gcc15/bin',ROOT/'build/sail/bin']))+os.pathsep+env['PATH']
    if not (ROOT/'build/ruby-gems/specifications'/f'bundler-{LOCK["bundler"]}.gemspec').exists():
        run('gem','install','bundler','--version',LOCK['bundler'],'--no-document',env=env)
    gemfile=SRC/'framework/src/act/data/Gemfile'
    gems=re.findall(r'^  (\S+) \(([^)]+)\) sha256=([0-9a-f]+)$',gemfile.with_name('Gemfile.lock').read_text(),re.M)
    gems=[x for x in gems if '-' not in x[1] or x[1].endswith('-x86_64-linux-gnu')]
    def get_gem(item):
        name,version,digest=item;filename=f'{name}-{version}.gem'
        download('https://rubygems.org/downloads/'+filename,ROOT/'build/act-gem-cache'/filename,digest)
    with concurrent.futures.ThreadPoolExecutor(max_workers=4) as pool:list(pool.map(get_gem,gems))
    run('bundle','install','--local','--gemfile',gemfile,env=env)
    udb=ROOT/'build/act-bundle/ruby/3.4.0/gems/udb-0.1.18/lib/udb'
    for name in ['espresso','eqntott','must','z3']:
        version=(udb/(name.upper()+'_VERSION')).read_text().strip()
        assert version==LOCK['udb_tools'][name]['version']
        asset='libz3' if name=='z3' else name
        url=f'https://github.com/riscv/riscv-unified-db/releases/download/{version}/{asset}-x64'
        dest=ROOT/'build/xdg-cache/udb'/name/version/'x64'/('libz3.so' if name=='z3' else name)
        checksum=dest.with_suffix('.checksum')
        digest=LOCK['udb_tools'][name]['sha256']
        download(url+('.so' if name=='z3' else ''),dest,digest);dest.chmod(0o755)
        checksum.write_text('SHA256:'+digest+'\n')
    run('uv','sync','--frozen','--no-dev','--project',SRC,env=env)
    run('uv','run','--no-dev','--project',SRC,'act','--help',env=env)
    print('ACT_TOOL_BOOTSTRAP_PASS',flush=True)


if __name__=='__main__':main()
