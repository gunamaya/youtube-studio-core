#!/usr/bin/env python3
"""Offline release builder, strict bundle verification, fresh installation.
Checksums detect corruption, not authenticity; acquire a trusted pinned release.
"""
import argparse, hashlib, json, os, re, shutil, stat, tempfile, zipfile
from pathlib import Path, PurePosixPath
import studio

LIMIT = 32 * 1024 * 1024
MANIFEST = 'checksums.sha256'
ALLOWED_ROOT = {'.gitignore', 'VERSION', 'AGENT.md', 'README.md', 'CHANGELOG.md', 'ROADMAP.md', 'SECURITY.md', 'SETUP_PROMPT.md', 'SOURCE_MAP.md', 'TEST_REPORT.md', 'setup.sh', MANIFEST}
ALLOWED_DIR = {'config','dashboard','docs','packs','profiles','schemas','skills','templates','tests','tools','workflows','.github'}


def allowed(name):
    p = PurePosixPath(name)
    studio.require(name == p.as_posix() and not p.is_absolute() and '..' not in p.parts and '\\' not in name and ':' not in name and all(re.fullmatch(r'[A-Za-z0-9_.-]+',part) for part in p.parts), 'unsafe release path')
    studio.require((len(p.parts)==1 and name in ALLOWED_ROOT) or (len(p.parts)>1 and p.parts[0] in ALLOWED_DIR), 'unapproved release path: '+name)
    studio.require(not any(part.startswith('.env') or part in ('__pycache__','node_modules','.git') for part in p.parts) and p.suffix.lower() not in {'.pyc','.pem','.key','.p12','.mp4','.wav','.zip'}, 'excluded release content')
    if p.parts[0]=='config':studio.require(name in ('config/channel.example.json','config/capabilities.example.json'), 'live config excluded')
    return p


def entries(root):
    root=Path(root)
    raw=studio.safe(root,MANIFEST).read_text(encoding='utf-8')
    found={}
    for line in raw.splitlines():
        m=re.fullmatch(r'([0-9a-f]{64})  (.+)',line);studio.require(m,'invalid checksum record')
        h,name=m.groups();allowed(name)
        studio.require(name!=MANIFEST and name.casefold() not in {k.casefold() for k in found},'duplicate or recursive checksum entry')
        f=studio.safe(root,name);studio.require(f.is_file() and studio.digest(f)==h,'checksum mismatch: '+name)
        found[name]=h
    studio.require({'VERSION','setup.sh','AGENT.md','tools/studio.py','tools/release_tools.py'}<=set(found),'required release files missing')
    return found


def verify_directory(root):
    root=Path(root);listed=entries(root);actual=set()
    for f in root.rglob('*'):
        studio.require(not f.is_symlink(),'symlink in extracted bundle')
        if f.is_file():actual.add(f.relative_to(root).as_posix())
    studio.require(actual==set(listed)|{MANIFEST},'unexpected or missing files in extracted bundle')
    return {'version':(root/'VERSION').read_text().strip(),'files':len(actual),'manifest_sha256':studio.digest(root/MANIFEST)}


def build(root, output):
    root=Path(root);output=Path(output);listed=entries(root)
    studio.require(not output.exists() and not output.is_symlink(),'output exists')
    with tempfile.TemporaryDirectory(dir=output.parent) as temp:
        f=Path(temp)/'release.zip'
        with zipfile.ZipFile(f,'w',compression=zipfile.ZIP_DEFLATED,compresslevel=9) as z:
            for name in sorted(set(listed)|{MANIFEST}):
                src=studio.safe(root,name);info=zipfile.ZipInfo(name,date_time=(2026,12,8,0,0,0));info.create_system=3
                info.external_attr=(stat.S_IFREG|(0o755 if name=='setup.sh' else 0o644))<<16
                info.compress_type=zipfile.ZIP_DEFLATED;z.writestr(info,src.read_bytes())
        # Validate archive before exposing it.
        extract(f,Path(temp)/'verify')
        with output.open('xb') as o, f.open('rb') as i:shutil.copyfileobj(i,o)
    return {'archive_sha256':studio.digest(output),'files':len(listed)+1,'version':(root/'VERSION').read_text().strip()}


def extract(archive, dest, expected=None):
    archive=Path(archive);dest=Path(dest)
    studio.require(not dest.exists() and not dest.is_symlink(),'destination already exists')
    studio.require(dest.parent.is_dir() and not dest.parent.is_symlink(),'destination parent must be an existing directory')
    if expected is not None:studio.require(re.fullmatch(r'[0-9a-f]{64}',expected) and studio.digest(archive)==expected,'archive digest mismatch')
    with tempfile.TemporaryDirectory(dir=dest.parent,prefix='.studio-install-') as t:
        root=Path(t)/'bundle';root.mkdir()
        with zipfile.ZipFile(archive) as z:
            seen=set();total=0
            for i in z.infolist():
                name=i.filename;allowed(name);mode=i.external_attr>>16
                studio.require(not i.is_dir() and stat.S_IFMT(mode) in (0,stat.S_IFREG) and not i.flag_bits&1,'unsupported ZIP member')
                studio.require(name.casefold() not in seen,'duplicate ZIP member');seen.add(name.casefold());total+=i.file_size
                studio.require(total<=LIMIT and len(seen)<=1000,'archive size/member limit exceeded')
                target=studio.safe(root,name);target.parent.mkdir(parents=True,exist_ok=True)
                with z.open(i) as src,target.open('xb') as dst:shutil.copyfileobj(src,dst)
                target.chmod(0o755 if name=='setup.sh' else 0o644)
        report=verify_directory(root)
        # Single operator; never overwrite an existing workspace.
        studio.require(not dest.exists() and not dest.is_symlink(),'destination appeared during extraction')
        root.rename(dest)
    return dict(report,archive_sha256=studio.digest(archive),installed_path=str(dest),external_actions=False)


def main():
    p=argparse.ArgumentParser();s=p.add_subparsers(dest='cmd',required=True)
    a=s.add_parser('verify');a.add_argument('root')
    a=s.add_parser('build');a.add_argument('output')
    a=s.add_parser('install');a.add_argument('archive');a.add_argument('destination');a.add_argument('--sha256',required=True)
    a=p.parse_args()
    try:
        r=verify_directory(a.root) if a.cmd=='verify' else build(studio.ROOT,a.output) if a.cmd=='build' else extract(a.archive,a.destination,a.sha256)
        studio.out(r)
    except (ValueError,KeyError,OSError,zipfile.BadZipFile) as e:raise SystemExit('BLOCKED: '+str(e))
if __name__=='__main__':main()
