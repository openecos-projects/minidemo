#!/usr/bin/env python3
"""Execute one stage in a user cgroup with fixed memory and CPU ceilings."""
import argparse
import os
from pathlib import Path
import subprocess
import time

ROOT=Path(__file__).resolve().parents[2]


def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('command',nargs=argparse.REMAINDER)
    args=parser.parse_args()
    command=args.command[1:] if args.command[:1]==['--'] else args.command
    assert command,'Supply a command after --'
    allowed=['PATH','ICS55_PDK_ROOT','YOSYS','OPENSTA','OPENROAD','VERILATOR',
             'CROSS_COMPILE','IVERILOG','VVP','IVERILOG_BASE','CX55_STD_LIB']
    environment=[f'--setenv={key}={os.environ[key]}' for key in allowed if key in os.environ]
    cpus=','.join(map(str,sorted(os.sched_getaffinity(0))[:8]))
    argv=['systemd-run','--user','--wait','--pipe','--collect',
          f'--unit=minidemo-pdk-stage-{time.time_ns()}',
          '--property=MemoryMax=32G','--property=MemorySwapMax=0',
          '--property=CPUQuota=800%','--property=TasksMax=128','--property=RuntimeMaxSec=7200',
          f'--property=WorkingDirectory={ROOT}',
          '--setenv=OMP_NUM_THREADS=8','--setenv=OPENBLAS_NUM_THREADS=1','--setenv=MKL_NUM_THREADS=1',
          *environment,'taskset','-c',cpus,*command]
    raise SystemExit(subprocess.run(argv,cwd=ROOT).returncode)


if __name__=='__main__':main()
