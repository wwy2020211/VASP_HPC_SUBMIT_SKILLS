#!/usr/bin/env python3
"""Synthetic unit/integration smoke tests; no Slurm, no VASP required."""
import json, subprocess, sys, tempfile
from pathlib import Path
SCRIPT=Path(__file__).with_name('band.py')
def run(*args,ok=True):
    p=subprocess.run([sys.executable,str(SCRIPT),*map(str,args)],capture_output=True,text=True)
    if (p.returncode==0)!=ok: raise AssertionError(f'{args}: {p.returncode}\n{p.stdout}\n{p.stderr}')
    return p
with tempfile.TemporaryDirectory() as td:
    r=Path(td); scf=r/'scf'; base=r/'base'; parts=r/'parts'; scf.mkdir(); base.mkdir()
    common='ISPIN=2\nNELECT=624\nENCUT=520\nGGA=PE\nLMAXMIX=4\nNBANDS=384\n'
    (scf/'INCAR').write_text(common+'ICHARG=2\n'); (base/'INCAR').write_text(common+'ICHARG=11\nISTART=0\nISYM=-1\nNSW=0\nKPAR=1\nNCORE=1\nLWAVE=.FALSE.\nLCHARG=.FALSE.\n')
    for f in ('POSCAR','POTCAR'):
        for d in (base,scf): (d/f).write_text('synthetic '+f)
    (scf/'CHGCAR').write_text('synthetic charge'); done='aborting loop because EDIFF is reached\nGeneral timing and accounting\n'
    (scf/'OUTCAR').write_text(done+'E-fermi : 5.0\n')
    # 9 segments x20 points, repeating endpoints
    nodes=[(0,0,0),(.5,0,0),(.5,.5,0),(0,.5,0),(0,0,0),(0,0,.5),(.5,0,.5),(.5,.5,.5),(0,.5,.5),(0,0,.5)]
    (base/'KPOINTS').write_text('synthetic\n20\nLine-mode\nReciprocal\n'+''.join(' '.join(map(str,x))+'\n'+' '.join(map(str,y))+'\n\n' for x,y in zip(nodes,nodes[1:])))
    run('prepare',base,scf,parts,'--size',15); m=json.loads((parts/'manifest.json').read_text()); assert len(m['points'])==180 and len(m['parts'])==12
    def fill(bad_target=False):
        for p in m['parts']:
            d=parts/p['dir']; (d/'run.ok').touch(); (d/'OUTCAR').write_text(done)
            with (d/'EIGENVAL').open('w') as f:
                f.write('80 80 1 2\na\nb\nc\nd\n624 '+str(p['n'])+' 384\n')
                for i,k in enumerate(m['points'][p['first']-1:p['first']-1+p['n']],p['first']):
                    f.write('\n'+' '.join(map(str,k))+' 1\n')
                    for b in range(1,385):
                        e=-30+b*.12
                        if i==21 and b==(200 if bad_target else 384): e+=.2
                        f.write(f'{b} {e:.8f} {e:.8f} 0 0\n')
    fill(); run('merge',parts,r/'strict',ok=False)
    run('merge',parts,r/'target','--bands',113,336); info=json.loads((r/'target/merge_info.json').read_text()); assert info['max_all_eV']>.19 and info['max_target_eV']==0 and (r/'target/BAND_OK').exists()
    fill(True); run('merge',parts,r/'bad','--bands',113,336,ok=False)
    fill(); p=parts/'part001'/'EIGENVAL'; p.write_text('\n'.join(p.read_text().splitlines()[:-1])); run('check',parts,'part001','--done',ok=False)
    fill(); (scf/'CHGCAR').write_text('changed'); run('merge',parts,r/'changed','--bands',113,336,ok=False)
print('PASS: 180→12x15, strict outer-band failure, target-window pass, target-band failure, truncated file failure, changed CHGCAR failure')
