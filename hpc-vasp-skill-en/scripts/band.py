#!/usr/bin/env python3
"""Fixed-density collinear ISPIN=2 only. Explicit reciprocal or line-mode path.
No automatic relaxation/SCF splitting. All output paths must be fresh.
"""
import argparse, hashlib, json, math, re, shutil
from pathlib import Path

def need(ok, msg):
    if not ok: raise ValueError(msg)

def sha(p):
    h=hashlib.sha256()
    with p.open('rb') as f:
        for b in iter(lambda:f.read(8*1024*1024),b''): h.update(b)
    return h.hexdigest()

def tags(path):
    d={}
    for line in path.read_text().splitlines():
        for x in re.split('[;]',re.split('[#!]',line,1)[0]):
            if '=' in x:
                k,v=x.split('=',1); k=k.strip().upper()
                need(k not in d,f'Duplicate INCAR tag {k} in {path}'); d[k]=v.strip()
    return d

def false(v): return v.strip('.').lower() in ('false','f')
def path_points(path):
    l=path.read_text().splitlines(); n=int(l[1].split()[0]); mode=l[2].strip().lower()
    need(n>0,'Automatic SCF mesh is not a band path')
    def row(x):
        a=list(map(float,x.split('!')[0].split()[:3])); need(len(a)==3 and all(map(math.isfinite,a)),'Invalid coordinate'); return a
    if mode.startswith('l'):
        need(n>=2 and l[3].strip().lower().startswith('r'),'Reciprocal line mode required')
        ends=[row(x) for x in l[4:] if x.split('!')[0].strip()]
        need(len(ends)>=2 and len(ends)%2==0,'Unpaired endpoints')
        return [[a[j]+(b[j]-a[j])*i/(n-1) for j in range(3)] for a,b in zip(ends[::2],ends[1::2]) for i in range(n)]
    need(mode.startswith('r'),'Reciprocal explicit path required')
    rows=[row(x) for x in l[3:] if x.split('!')[0].strip()]; need(len(rows)==n,'Explicit count mismatch; tetrahedron blocks not supported'); return rows

def ef_of(p):
    v=re.findall(r'E-fermi\s*:\s*([-+\d.Ee]+)',p.read_text(errors='replace')); need(v,'No SCF EF'); return float(v[-1])

def finished(p, electronic=True):
    normal=conv=False
    with p.open(errors='replace') as f:
        for l in f:
            normal |= 'General timing and accounting' in l
            conv |= 'aborting loop because EDIFF is reached' in l
    need(normal and (conv or not electronic),f'Incomplete or unconverged: {p}')

def prepare(a):
    base,scf,root=map(lambda x:Path(x).resolve(),(a.base,a.scf,a.root)); need(not root.exists(),'Use a new run directory')
    need(a.size>0,'positive shard size required')
    t=tags(base/'INCAR'); st=tags(scf/'INCAR')
    for k,v in {'ICHARG':'11','ISTART':'0','ISPIN':'2','ISYM':'-1','NSW':'0','KPAR':'1','NCORE':'1'}.items(): need(t.get(k)==v,f'Explicit {k}={v} required')
    for k in ('LWAVE','LCHARG','LAECHG','LWANNIER90','LWANNIER90_RUN','LWRITE_MMN_AMN','LHFCALC','LSORBIT','LNONCOLLINEAR'):
        need(false(t.get(k,'.FALSE.')),f'{k} must be false')
    for k in ('LWAVE','LCHARG'): need(k in t,f'Explicit {k}=.FALSE. required')
    need('NPAR' not in t,'Remove NPAR'); need('NBANDS' in t and 'NELECT' in t,'Set NBANDS and NELECT explicitly')
    nb=int(t['NBANDS']); ne=float(t['NELECT']); need(nb>0 and math.isfinite(ne),'Invalid NBANDS/NELECT')
    finished(scf/'OUTCAR'); ef=ef_of(scf/'OUTCAR'); need((scf/'CHGCAR').stat().st_size>0,'Missing SCF CHGCAR')
    # Strict byte equality of structure and PAW data. Users must additionally verify physics tags.
    for f in ('POSCAR','POTCAR'): need(sha(base/f)==sha(scf/f),f'{f} differs from SCF')
    for k in ('ENCUT','GGA','METAGGA','LDAU','LDAUTYPE','LDAUL','LDAUU','LDAUJ','LMAXMIX','LASPH','ISPIN','NELECT','PREC','LREAL','SAXIS','LHFCALC','LSORBIT','LNONCOLLINEAR','NGX','NGY','NGZ','NGXF','NGYF','NGZF','ISMEAR','SIGMA'):
        need(t.get(k,'').upper().split()==st.get(k,'').upper().split(),f'SCF/BAND explicit {k} mismatch; review and reconcile inputs before use')
    need(false(st.get('LHFCALC','.FALSE.')) and st.get('METAGGA','').upper() in ('','NONE','--'),'Hybrid/meta-GGA not supported by this workflow')
    pts=path_points(base/'KPOINTS'); need(pts,'Empty path')
    root.mkdir(parents=True); hashes={f:sha(base/f) for f in ('INCAR','POSCAR','POTCAR','KPOINTS')}
    parts=[]
    for i,start in enumerate(range(0,len(pts),a.size),1):
        d=root/f'part{i:03d}'; d.mkdir(); p=pts[start:start+a.size]
        for f in ('INCAR','POSCAR','POTCAR'): shutil.copy2(base/f,d/f)
        (d/'KPOINTS').write_text(f'Original indices {start+1}-{start+len(p)}\n{len(p)}\nReciprocal\n'+''.join(' '.join(f'{v:.12f}' for v in x)+' 1\n' for x in p))
        (d/'CHGCAR').symlink_to(scf/'CHGCAR'); (d/'kfirst.txt').write_text(f'{start+1} {len(p)}\n')
        parts.append({'dir':d.name,'first':start+1,'n':len(p),'khash':sha(d/'KPOINTS')})
    # SCF CHGCAR may be large: hash once now and once in merge; use immutable source.
    m=dict(scf=str(scf),ne=ne,nb=nb,ef=ef,points=pts,parts=parts,hashes=hashes,chg_sha=sha(scf/'CHGCAR'))
    (root/'manifest.json').write_text(json.dumps(m,indent=2)); (root/'parts.txt').write_text(''.join(x['dir']+'\n' for x in parts)); print(f'{len(pts)} k points, {len(parts)} shards, EF={ef}')

def eigen(path,n,nb,ne):
    with path.open() as f:
        header=[next(f) for _ in range(5)]; need(int(header[0].split()[-1])==2,'Not spin-polarized EIGENVAL')
        x,y,z=next(f).split()[:3]; need(abs(float(x)-ne)<1e-6 and int(y)==n and int(z)==nb,f'{path}: NELECT/NKPTS/NBANDS mismatch')
        rows=[]
        for _ in range(n):
            l=next(f).split()
            while not l: l=next(f).split()
            need(len(l)==4,'Invalid k row'); k=list(map(float,l[:3])); need(all(map(math.isfinite,k)),'Nonfinite k')
            b=[]
            for i in range(nb):
                l=next(f).split(); need(len(l)==5 and int(l[0])==i+1,'Invalid band row')
                v=list(map(float,l[1:])); need(all(map(math.isfinite,v)),'Nonfinite band data'); b.append(v)
            rows.append((k,b))
        need(not f.read().strip(),'Unexpected extra data'); return header,rows

def check(a):
    root=Path(a.root).resolve(); m=json.loads((root/'manifest.json').read_text()); p=next(x for x in m['parts'] if x['dir']==a.part); d=root/a.part
    for f in ('INCAR','POSCAR','POTCAR'): need(sha(d/f)==m['hashes'][f],f'{d}/{f} changed')
    need(sha(d/'KPOINTS')==p['khash'],'KPOINTS changed'); need((d/'CHGCAR').resolve()==(Path(m['scf'])/'CHGCAR').resolve(),'CHGCAR link changed')
    if a.done:
        finished(d/'OUTCAR'); h,r=eigen(d/'EIGENVAL',p['n'],m['nb'],m['ne']); start=p['first']-1
        for i,(k,b) in enumerate(r): need(kmatch(k,m['points'][start+i]),f'k-point mismatch {start+i+1}')

def kmatch(k,p): return all(abs(x-y-round(x-y))<2e-6 for x,y in zip(k,p))

def merge(a):
    root,out=Path(a.root).resolve(),Path(a.out).resolve(); need(not out.exists(),'Use fresh merge output directory'); m=json.loads((root/'manifest.json').read_text()); nb,ne,ef=m['nb'],m['ne'],m['ef']; need(a.tol>0 and a.window>0,'Positive tolerance and window required')
    lo,hi=a.bands or (1,nb); need(1<=lo<=hi<=nb,'Invalid target bands (1-based VASP indices)')
    need(sha(Path(m['scf'])/'CHGCAR')==m['chg_sha'],'SCF CHGCAR changed since preparation'); finished(Path(m['scf'])/'OUTCAR'); need(abs(ef_of(Path(m['scf'])/'OUTCAR')-ef)<1e-8,'SCF EF changed')
    rows=[]; header=None
    for p in m['parts']:
        d=root/p['dir']; need((d/'run.ok').is_file(),f'{d} no run.ok'); check(argparse.Namespace(root=root,part=p['dir'],done=True)); h,r=eigen(d/'EIGENVAL',p['n'],nb,ne)
        if header is None: header=h
        rows.extend(r)
    pts=m['points']; need(len(rows)==len(pts),'Path size mismatch')
    worst=target=window=0.; pairs=0; where=None
    for i in range(len(pts)):
        for j in range(i):
            if not kmatch(pts[i],pts[j]): continue
            pairs+=1
            for b,(x,y) in enumerate(zip(rows[i][1],rows[j][1]),1):
                for q in (0,1):
                    e=abs(x[q]-y[q]);
                    if e>worst: worst=e; where=[j+1,i+1,b,q+1]
                    if lo<=b<=hi: target=max(target,e)
                    if min(abs(x[q]-ef),abs(y[q]-ef))<=a.window: window=max(window,e)
    info=dict(nk=len(pts),nb=nb,ne=ne,ef_scf=ef,duplicate_pairs=pairs,max_all_eV=worst,max_target_eV=target,max_window_eV=window,worst_location=where,target_bands=[lo,hi],window_eV=a.window,tolerance_eV=a.tol,notes='Raw shard occupations and artificial uniform weights are NOT global SCF occupations; no DOS or total-energy use. PROCAR/vasprun.xml remain per-shard. Duplicate agreement is necessary but not a full accuracy test.')
    print(json.dumps(info,indent=2)); need(pairs>0 or a.allow_no_duplicates,'No repeated k points: add independent overlap/pilot or explicitly allow'); need(target<=a.tol and window<=a.tol,'Target-band or energy-window discrepancy too large')
    if worst>a.tol: print('WARNING: outer bands not certified; retained unchanged')
    out.mkdir(parents=True)
    with (out/'EIGENVAL').open('w') as f:
        f.writelines(header); f.write(f' {ne:g} {len(pts)} {nb}\n')
        for k,(_,b) in zip(pts,rows):
            f.write('\n '+' '.join(f'{x:.12f}' for x in k)+f' {1/len(pts):.12f}\n')
            for i,v in enumerate(b,1): f.write(f'{i:5d} '+' '.join(f'{x:.12f}' for x in v)+'\n')
    (out/'EF.dat').write_text(f'{ef:.12f}\n'); (out/'merge_info.json').write_text(json.dumps(info,indent=2)); (out/'BAND_OK').touch()

if __name__=='__main__':
    p=argparse.ArgumentParser(description=__doc__); sub=p.add_subparsers(dest='cmd',required=True)
    q=sub.add_parser('prepare'); q.add_argument('base'); q.add_argument('scf'); q.add_argument('root'); q.add_argument('--size',type=int,default=15); q.set_defaults(fn=prepare)
    q=sub.add_parser('check'); q.add_argument('root'); q.add_argument('part'); q.add_argument('--done',action='store_true'); q.set_defaults(fn=check)
    q=sub.add_parser('merge'); q.add_argument('root'); q.add_argument('out'); q.add_argument('--bands',nargs=2,type=int); q.add_argument('--window',type=float,default=5); q.add_argument('--tol',type=float,default=.05); q.add_argument('--allow-no-duplicates',action='store_true'); q.set_defaults(fn=merge)
    a=p.parse_args(); a.fn(a)
