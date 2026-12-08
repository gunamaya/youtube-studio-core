#!/usr/bin/env python3
"""Opt-in local HyperFrames CLI wrapper. Does not install or use cloud rendering.
Run only reviewed projects in a network-restricted, credential-free sandbox.
"""
import argparse,json,os,shutil,subprocess,tempfile,time
from pathlib import Path
from production_render import require,probe,sha,publish


def command(project, expected_version):
    p=Path(project).resolve();pkg=p/'node_modules/hyperframes/package.json'; cli=p/'node_modules/.bin/hyperframes'
    require(pkg.is_file() and cli.is_file(),'preinstalled local HyperFrames required')
    require(pkg.resolve().is_relative_to(p) and cli.resolve().is_relative_to(p),'runtime outside project')
    require(json.loads(pkg.read_text())['version']==expected_version,'runtime pin mismatch')
    require((p/'package-lock.json').is_file(),'npm lockfile required')
    require(shutil.which('node') is not None,'Node missing')
    return p,cli


def render(project,version,output,timeout=600):
    p,cli=command(project,version);out=Path(output).absolute();require(out.suffix=='.mp4' and not out.exists() and not out.is_symlink(),'new MP4 required')
    started=time.monotonic();lock=sha(p/'package-lock.json')
    # Minimal environment, but not a security sandbox: caller must restrict network and filesystem.
    env={k:os.environ[k] for k in ('PATH','HOME','LANG','LC_ALL','TMPDIR') if k in os.environ};env.update(HYPERFRAMES_NO_OPTIONAL_INSTALL='1',HYPERFRAMES_NO_TELEMETRY='1',DO_NOT_TRACK='1')
    require(not (p/'.env').exists(),'remove project .env from isolated render workspace')
    with tempfile.TemporaryDirectory(dir=out.parent) as t:
        f=Path(t)/'render.mp4';subprocess.run([str(cli),'render','--output',str(f)],cwd=p,env=env,check=True,timeout=timeout)
        info=probe(f);require(any(x['codec_type']=='video' for x in info['streams']),'missing video stream');require(sha(p/'package-lock.json')==lock,'lockfile changed during render')
        result={'version':version,'lock_sha256':lock,'master_sha256':sha(f),'wall_seconds':round(time.monotonic()-started,3),'duration_seconds':float(info['format']['duration']),'output_bytes':f.stat().st_size};publish(f,out)
    return result


if __name__=='__main__':
    p=argparse.ArgumentParser();p.add_argument('project');p.add_argument('output');p.add_argument('--version',required=True);p.add_argument('--timeout',type=int,default=600);p.add_argument('--reviewed-isolated-project',action='store_true');a=p.parse_args();require(a.reviewed_isolated_project,'explicit reviewed isolated project required');print(json.dumps(render(a.project,a.version,a.output,a.timeout),indent=2))
