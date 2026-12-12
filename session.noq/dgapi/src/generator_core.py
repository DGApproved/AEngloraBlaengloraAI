#!/usr/bin/env python3
"""AItech Generator Core.

Visual sibling of Orchestrator Core.  The model library is shared, while
compatibility is purpose-relative.  UNKNOWN is preserved as a diagnostic state:
an unfamiliar architecture, incomplete/corrupt download, or a merely new format
must not be silently called incompatible.
"""
import json, os, re, shlex, shutil, subprocess, sys, time, urllib.request, urllib.parse
from pathlib import Path

_env_root=os.environ.get('AITECH_ROOT'); _fallback=(Path(__file__).resolve().parent.parent.parent.parent if len(Path(__file__).resolve().parents)>3 else Path(__file__).resolve().parent)
AITECH_ROOT = Path(_env_root or _fallback).resolve()
AIDEV_ROOT = Path(os.environ.get('AIDEV_ROOT', AITECH_ROOT / 'AIDev')).resolve()
MODELS_DIR = Path(os.environ.get('GENERATOR_MODELS_DIR', AIDEV_ROOT / 'models')).resolve()
OUT_ROOT = Path(os.environ.get('GENERATOR_OUTPUT_ROOT', AITECH_ROOT/'session.noq/dgapi/generated')).resolve()
IMAGES = OUT_ROOT/'images'; VIDEOS=OUT_ROOT/'videos'; QUEUE=OUT_ROOT/'queue'; LOGS=OUT_ROOT/'logs'
INPUT_IMAGES=AITECH_ROOT/'session.noq/dgapi/input/images'
for p in (MODELS_DIR, IMAGES, VIDEOS, QUEUE, LOGS, INPUT_IMAGES): p.mkdir(parents=True, exist_ok=True)
PREFS=OUT_ROOT/'generator.prefs.json'

VISUAL_HINTS=('image','vision','diffusion','stable-diffusion','sdxl','flux','video','multimodal','clip','vae','mmproj')
TEXT_HINTS=('llama','gpt','mistral','phi','text','instruct','chat')

def gguf_health(path:Path):
    try:
        if path.stat().st_size < 32: return False, 'file too small'
        with path.open('rb') as f: magic=f.read(4)
        if magic != b'GGUF': return False, 'GGUF magic missing'
        return True, 'GGUF header readable'
    except OSError as e: return False, str(e)

def classify(path:Path, purpose='generator'):
    ok, reason=gguf_health(path)
    if not ok: return 'unknown', reason
    name=path.name.lower()
    if purpose=='generator':
        if any(k in name for k in VISUAL_HINTS): return 'compatible','visual/multimodal marker'
        if any(k in name for k in TEXT_HINTS): return 'incompatible','recognized text-oriented marker'
        return 'unknown','valid GGUF; visual compatibility not established'
    if any(k in name for k in VISUAL_HINTS): return 'incompatible','recognized visual-oriented marker'
    if any(k in name for k in TEXT_HINTS): return 'compatible','recognized text-oriented marker'
    return 'unknown','valid GGUF; text compatibility not established'

def models(): return sorted(MODELS_DIR.glob('*.gguf'), key=lambda p:p.name.lower())
def show_models():
    print('\nGenerator model library:', MODELS_DIR)
    ms=models()
    if not ms: print('  (no GGUF models found)')
    for i,p in enumerate(ms,1):
        st,why=classify(p)
        print(f'  {i:>2}) {p.name} [{st}]')
    return ms

def download_model():
    src=input('URL or local .gguf path: ').strip().strip('"\'')
    if not src: return
    try:
        if re.match(r'^https?://',src):
            name=Path(urllib.parse.urlparse(src).path).name or f'generator-{int(time.time())}.gguf'
            if not name.lower().endswith('.gguf'): name += '.gguf'
            tmp=MODELS_DIR/(name+'.part')
            print('[Generator] Downloading to',tmp)
            urllib.request.urlretrieve(src,tmp)
            dest=MODELS_DIR/name; tmp.replace(dest)
        else:
            p=Path(src).expanduser().resolve()
            if not p.is_file() or p.suffix.lower()!='.gguf': print('[!] Not a GGUF file.'); return
            dest=MODELS_DIR/p.name
            if p != dest: shutil.copy2(p,dest)
        st,why=classify(dest)
        print(f'[Generator] Added {dest.name} [{st}] — {why}')
    except Exception as e: print('[!] Download/import failed:',e)

def delete_model():
    ms=show_models()
    try: idx=int(input('Delete model #: '))-1
    except: return
    if not (0<=idx<len(ms)): return
    p=ms[idx]
    if input(f'Delete {p.name}? [y/N]: ').strip().lower()=='y': p.unlink(); print('[Generator] Deleted',p.name)

def rename_model():
    ms=show_models()
    try: idx=int(input('Rename model #: '))-1
    except: return
    if not (0<=idx<len(ms)): return
    new=input('New name: ').strip()
    if not new:return
    if not new.lower().endswith('.gguf'):new+='.gguf'
    ms[idx].rename(MODELS_DIR/new)

def select_model():
    ms=show_models()
    try: idx=int(input('Select model #: '))-1
    except:return None
    if not (0<=idx<len(ms)): return None
    p=ms[idx]; st,why=classify(p)
    print(f'{p.name} [{st}] — {why}')
    if st=='incompatible': print('[Generator] This file remains manageable here, but Generator will not run it.')
    if st=='unknown': print('[Generator] UNKNOWN may mean new/unclassified format or a damaged/incomplete download.')
    return p if st=='compatible' else None

def emit_request(model:Path|None,prompt:str,media='image',source='USER'):
    rid=f'{int(time.time()*1000)}-{os.getpid()}'
    req={'request_id':rid,'source':source,'prompt':prompt,'media_type':media,
         'model':model.name if model else None,'created_ms':int(time.time()*1000),
         'output_dir':str(IMAGES if media=='image' else VIDEOS)}
    q=QUEUE/f'{rid}.json'; q.write_text(json.dumps(req,indent=2),encoding='utf-8')
    cmd=os.environ.get('GENERATOR_COMMAND','').strip()
    if not cmd:
        print('[Generator] Request queued:',q)
        print('[Generator] No GENERATOR_COMMAND backend configured; no media is falsely claimed generated.')
        return
    env=os.environ.copy(); env.update({'GENERATOR_PROMPT':prompt,'GENERATOR_MODEL':str(model or ''),
        'GENERATOR_OUTPUT_DIR':str(IMAGES if media=='image' else VIDEOS),'GENERATOR_REQUEST_ID':rid})
    try:
        rc=subprocess.call(cmd,shell=True,env=env)
        print('[Generator] backend exit status',rc)
    except Exception as e: print('[Generator] backend failed:',e)

def main():
    selected=None
    while True:
        print('\n=== AItech Generator Core ===')
        print('Model library:',MODELS_DIR)
        print('1) Begin Generator')
        print('2) Select Model')
        print('3) Download Model')
        print('4) Delete Model')
        print('5) Rename Model')
        print('6) Model Information')
        print('7) Generator Settings')
        print('8) Return')
        ch=input('generator> ').strip()
        if ch=='1':
            if selected is None: selected=select_model()
            if selected:
                prompt=input('generation prompt> ').strip()
                if prompt: emit_request(selected,prompt,'image')
        elif ch=='2': selected=select_model()
        elif ch=='3': download_model()
        elif ch=='4': delete_model()
        elif ch=='5': rename_model()
        elif ch=='6': show_models()
        elif ch=='7':
            print('GENERATOR_COMMAND=',os.environ.get('GENERATOR_COMMAND','(not configured)'))
            print('Images:',IMAGES); print('Videos:',VIDEOS); print('Input images:',INPUT_IMAGES)
        elif ch in ('8','q','quit','exit'): break
if __name__=='__main__': main()
