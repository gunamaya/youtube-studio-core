#!/usr/bin/env python3
import subprocess,sys,json
if len(sys.argv)!=2:raise SystemExit('usage: media_probe.py FILE')
p=subprocess.run(['ffprobe','-v','error','-show_streams','-show_format','-of','json',sys.argv[1]],check=True,capture_output=True,text=True)
print(json.dumps(json.loads(p.stdout),indent=2))
