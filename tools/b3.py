#!/usr/bin/env python3
"""Budokai 3 USA: disc validation, decomp-driven EE seeds, native build/launch."""
import argparse
from bisect import bisect_right
from collections import deque
import hashlib
import json
import os
from pathlib import Path
import re
import shutil
import struct
import subprocess
import sys
import tempfile
import urllib.request
import zipfile

ROOT = Path(__file__).resolve().parent.parent
NAME = 'budokai3-usa'
ELF_NAME = 'SLUS_209.98'
SHA256 = 'c9e0dc83c434edd6021d88ab38f1b5d2c3cdc2f34e4f438c658e34259699d1b1'
MD5 = 'a0d2708790227c28cd770a05b3d8af28'
SIZE = 3605552
ENTRY = 0x100008
# Original ELF describes one WAX segment. Splat establishes the actual EE text limit.
CODE_LO, CODE_HI = 0x100000, 0x310908
SECTOR = 2048
REPOS = {'native': ('exoteric33', 'ps2-native-recomp', 'scripts/port.sh'),
         'decomp': ('manumastro', 'Budokai3Decomp', 'config/SLUS_209.98.yaml')}

class B3Error(Exception): pass

def sha(data): return hashlib.sha256(data).hexdigest()

def write_atomic(path, data):
    path.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.NamedTemporaryFile(dir=path.parent, delete=False) as f:
        name = f.name
        f.write(data)
    try: os.replace(name, path)
    finally:
        if os.path.exists(name): os.unlink(name)

def write_json(path, data):
    write_atomic(path, (json.dumps(data, indent=2, sort_keys=True)+'\n').encode('utf-8'))

def check_elf(data):
    if len(data) != SIZE or sha(data) != SHA256:
        raise B3Error(f'Wrong executable revision: size={len(data)}, SHA256={sha(data)}; expected original USA SLUS_209.98, not Greatest Hits/Collector\'s Edition/PAL.')
    if data[:7] != b'\x7fELF\x01\x01\x01' or struct.unpack_from('<HH', data, 16) != (2, 8):
        raise B3Error('Not a little-endian MIPS ELF32 executable')
    entry, phoff = struct.unpack_from('<II', data, 24)
    if entry != ENTRY: raise B3Error('Unexpected ELF entry point')
    typ, off, va, _, filesz, memsz, flags, _ = struct.unpack_from('<8I', data, phoff)
    if (typ, off, va, filesz, memsz, flags) != (1, 0x80, CODE_LO, 0x370200, 0x4d0100, 7):
        raise B3Error('Unexpected ELF load layout')
    return {'size': len(data), 'sha256': SHA256, 'md5': MD5, 'entry': hex(entry),
            'load_address': hex(va), 'file_bytes': filesz, 'memory_bytes': memsz,
            'ee_text': [hex(CODE_LO), hex(CODE_HI)]}

def both32(raw, at):
    le = struct.unpack_from('<I', raw, at)[0]; be = struct.unpack_from('>I', raw, at+4)[0]
    if le != be: raise B3Error('Invalid ISO9660 dual-endian field')
    return le

class ISO:
    """Read-only ISO9660 primary volume reader; only the root boot files are needed."""
    def __init__(self, path): self.path = Path(path)
    def __enter__(self):
        self.f = self.path.open('rb'); self.size = self.path.stat().st_size
        try:
            self.root = self.find_root()
            return self
        except BaseException:
            self.f.close(); raise
    def __exit__(self, *args): self.f.close()
    def read(self, off, n):
        if off < 0 or n < 0 or off+n > self.size: raise B3Error('ISO extent outside image')
        self.f.seek(off); data = self.f.read(n)
        if len(data) != n: raise B3Error('Short ISO read')
        return data
    def record(self, rec):
        if len(rec) < 34 or rec[0] != len(rec) or 33+rec[32] > len(rec):
            raise B3Error('Invalid ISO directory record')
        name = rec[33:33+rec[32]]
        if rec[26] or rec[27] or rec[25] & 0x80: raise B3Error('Interleaved/multi-extent root entry unsupported')
        return name, (both32(rec, 2)+rec[1])*SECTOR, both32(rec, 10), rec[25]
    def find_root(self):
        for sector in range(16, min(144, self.size//SECTOR)):
            v = self.read(sector*SECTOR, SECTOR)
            if v[1:6] != b'CD001' or v[6] != 1: raise B3Error('Not a plain ISO9660 DVD image')
            if v[0] == 255: break
            if v[0] != 1: continue
            if struct.unpack_from('<H', v, 128)[0] != SECTOR or struct.unpack_from('>H', v, 130)[0] != SECTOR:
                raise B3Error('Unsupported ISO logical block size')
            _, off, n, flags = self.record(v[156:156+v[156]])
            if not flags & 2 or n > 16*1024*1024: raise B3Error('Invalid ISO root directory')
            return off, n
        raise B3Error('No primary volume descriptor')
    def files(self):
        raw = self.read(*self.root); pos = 0; result = {}
        while pos < len(raw):
            length = raw[pos]
            if not length:
                pos = (pos//SECTOR+1)*SECTOR; continue
            if length > len(raw)-pos or pos%SECTOR+length > SECTOR: raise B3Error('Invalid ISO directory record length')
            rec = raw[pos:pos+length]; pos += length
            # Skip directories before validating file-specific extent modes.
            if len(rec) < 34: raise B3Error('Truncated ISO directory record')
            if rec[25] & 2: continue
            # Other files can be multi-extent, but the boot files cannot.
            name = rec[33:33+rec[32]].decode('ascii', errors='replace').split(';', 1)[0].upper()
            if name not in ('SYSTEM.CNF', ELF_NAME): continue
            _, off, n, _ = self.record(rec)
            if name in result: raise B3Error(f'Duplicate ISO root file: {name}')
            result[name] = (off, n)
        return result
    def boot(self):
        files = self.files()
        if 'SYSTEM.CNF' not in files or ELF_NAME not in files: raise B3Error('Required root boot files missing')
        if files['SYSTEM.CNF'][1] > 65536: raise B3Error('SYSTEM.CNF too large')
        text = self.read(*files['SYSTEM.CNF']).decode('utf-8-sig', errors='replace')
        match = re.search(r'^\s*BOOT2\s*=\s*cdrom0?:[\\/]+' + re.escape(ELF_NAME) + r'(?:;1)?\s*$', text, re.I|re.M)
        if not match: raise B3Error('SYSTEM.CNF does not boot original USA SLUS_209.98')
        if files[ELF_NAME][1] != SIZE: raise B3Error('ISO boot ELF has wrong size')
        elf = self.read(*files[ELF_NAME]); check_elf(elf)
        return elf

def select_iso(root, explicit=None):
    paths = [Path(explicit).expanduser().resolve()] if explicit else sorted(p.resolve() for p in root.iterdir() if p.is_file() and p.suffix.lower() == '.iso')
    if not paths: raise B3Error('Place your uncompressed Budokai 3 USA .iso beside Build.cmd, or drag the ISO onto Build.cmd.')
    good = []; bad = []
    for path in paths:
        try:
            with ISO(path) as iso: elf = iso.boot()
            good.append((path, elf))
        except (B3Error, OSError) as e: bad.append(f'{path.name}: {e}')
    if len(good) != 1:
        if good: raise B3Error('Multiple compatible ISOs; drag the one you want onto Build.cmd or Play.cmd.')
        raise B3Error('No compatible ISO:\n  ' + '\n  '.join(bad))
    path, elf = good[0]
    local = root / ELF_NAME
    if local.is_file():
        supplied = local.read_bytes(); check_elf(supplied)
        if supplied != elf: raise B3Error('Loose ELF does not match ISO boot ELF')
        elf = supplied
    print(f'ISO: {path}\nELF: {ELF_NAME}, exact USA revision', flush=True)
    return path, elf

# Read splat's symbol format, and address-named C declarations/calls/assembly placeholders.
SYM = re.compile(r'^\s*([^\s=]+)\s*=\s*0x([0-9a-fA-F]+)\s*;\s*//\s*(.*)$')
FUNC_TYPE = re.compile(r'\btype\s*:\s*func\b', re.I)
C_LEX = re.compile(r'//[^\n]*|/\*.*?\*/|"(?:\\.|[^"\\])*"|\'(?:\\.|[^\'\\])*\'', re.S)
C_FUNC = re.compile(r'\bfunc_([0-9a-fA-F]{8})\s*\(')
C_ASM = re.compile(r'\bINCLUDE_ASM\s*\(\s*,\s*func_([0-9a-fA-F]{8})\s*\)')

def scrub_c(text):
    return C_LEX.sub(lambda m: ' ' + '\n'*m.group().count('\n'), text)

def collect_symbols(decomp, elf, named_only=False):
    check_elf(elf)
    config = decomp/'config'; yaml = config/'SLUS_209.98.yaml'
    if not yaml.is_file(): raise B3Error('Budokai3Decomp configuration is missing')
    # Only import files listed in the exact Splat config, not other revisions' maps.
    lines = yaml.read_text(encoding='utf-8').splitlines(); maps = []; active = False
    for line in lines:
        if re.match(r'^\s*symbol_addrs_path\s*:', line): active = True; continue
        if not active: continue
        m = re.match(r'^\s*-\s+(config/[\w./-]+\.txt)\s*(?:#.*)?$', line)
        if not m:
            if not line.strip() or line.lstrip().startswith('#'): continue
            break
        p = (decomp/m.group(1)).resolve()
        if not p.is_relative_to(config.resolve()): raise B3Error('Unsafe symbol path')
        maps.append(p)
    if not maps: raise B3Error('Cannot locate symbol_addrs_path list in Splat config; upstream may have changed.')
    result = {}; rejected = []; counts = {}
    def add(addr, name, source, confidence):
        if addr%4 or not CODE_LO <= addr < CODE_HI:
            rejected.append({'address':hex(addr),'name':name,'source':source,'reason':'outside verified EE code or unaligned'}); return
        item = result.setdefault(addr, {'names':set(), 'sources':set(), 'confidence':set()})
        item['names'].add(name); item['sources'].add(source); item['confidence'].add(confidence)
        counts[confidence] = counts.get(confidence, 0)+1
    for path in maps:
        if not path.is_file(): raise B3Error(f'Missing symbol map {path}')
        for line in path.read_text(encoding='utf-8', errors='replace').splitlines():
            m = SYM.match(line)
            if not m or not FUNC_TYPE.search(m.group(3)): continue
            add(int(m.group(2),16),m.group(1),path.relative_to(decomp.resolve()).as_posix(), 'map-inferred' if 'guess' in m.group(3).lower() else 'map')
    if not result: raise B3Error('No function symbols imported; refusing to build silently without decomp integration')
    named_count = len(result)
    if not named_only:
        for path in sorted((decomp/'src').rglob('*.c')):
            source = path.relative_to(decomp).as_posix()
            text = scrub_c(path.read_text(encoding='utf-8', errors='replace'))
            # Keep source hints separate from named map confidence; do not compile the PS2 C as host C.
            for at in set(C_FUNC.findall(text)+C_ASM.findall(text)):
                add(int(at,16),'func_'+at.upper(),source,'source-address-hint')
    add(ENTRY,'_start','verified ELF entry','elf')
    if not named_only and not (decomp/'src').is_dir(): raise B3Error('Missing decomp src directory')
    rows = [{'address':f'0x{addr:08X}', **{k:sorted(v) for k,v in item.items()}} for addr,item in sorted(result.items())]
    return result, {'named_map_addresses':named_count, 'unique_entries':len(result), 'occurrences':counts,'rejected':rejected,'symbols':rows,'named_only':named_only}

def make_analysis_elf(elf, symbols):
    """Append real ELF32 section/symbol metadata, leaving all PT_LOAD bytes unchanged.

    The native recompiler reads .text and STT_FUNC. The runner still receives the
    original core.elf, not this auxiliary file. No machine code is rewritten.
    """
    check_elf(elf)
    out = bytearray(elf)
    def append(data, align=4):
        out.extend(b'\0' * ((-len(out)) % align)); pos=len(out); out.extend(data); return pos
    names = bytearray(b'\0'); offsets={}
    for name in ('.text','.data','.bss','.strtab','.symtab','.shstrtab'):
        offsets[name]=len(names); names.extend(name.encode('ascii')+b'\0')
    strings=bytearray(b'\0'); table=bytearray(16)  # ELF mandatory null symbol
    for addr, item in sorted(symbols.items()):
        if addr%4 or not CODE_LO <= addr < CODE_HI: raise B3Error('Invalid analysis symbol')
        name=sorted(item['names'],key=lambda n:(n.startswith('func_'),n))[0]
        off=len(strings); strings.extend(name.encode('utf-8')+b'\0')
        table.extend(struct.pack('<IIIBBH',off,addr,0,0x12,0,1))  # STB_GLOBAL, STT_FUNC, .text
    strings_off=append(strings); table_off=append(table); names_off=append(names)
    def section(name,typ,flags,addr,off,size,link=0,info=0,align=1,entsize=0):
        return struct.pack('<10I',offsets[name],typ,flags,addr,off,size,link,info,align,entsize)
    sections=bytes(40)
    sections+=section('.text',1,6,CODE_LO,0x80,CODE_HI-CODE_LO,align=4)
    sections+=section('.data',1,3,CODE_HI,0x80+CODE_HI-CODE_LO,0x470200-CODE_HI,align=4)
    sections+=section('.bss',8,3,0x470200,0x370280,0x15ff00,align=16)
    sections+=section('.strtab',3,0,0,strings_off,len(strings))
    sections+=section('.symtab',2,0,0,table_off,len(table),link=4,info=1,align=4,entsize=16)
    sections+=section('.shstrtab',3,0,0,names_off,len(names))
    shoff=append(sections)
    struct.pack_into('<I',out,32,shoff)
    struct.pack_into('<HHH',out,46,40,7,6)
    assert out[52:0x370280]==elf[52:0x370280]
    return bytes(out)

PORT_ANCHOR = '\"$tools/eerecomp\" \"$elf\" --entries'
PORT_REPLACEMENT = '\"$tools/eerecomp\" \"${B3_ANALYSIS_ELF:-$elf}\" --entries'

def wire_analysis_input(port):
    """Small, idempotent local patch; never alters the runtime/exploration ELF."""
    text=port.read_text(encoding='utf-8')
    if text.count(PORT_REPLACEMENT)==1 and PORT_ANCHOR not in text: return
    if text.count(PORT_ANCHOR)!=1 or PORT_REPLACEMENT in text:
        raise B3Error('Upstream translator invocation changed; cannot safely install analysis-only ELF hook. Use --raw-analysis or review port.sh.')
    # Preserve the executable bit on Linux (atomic replacement would change it).
    mode=port.stat().st_mode
    write_atomic(port,text.replace(PORT_ANCHOR,PORT_REPLACEMENT,1).encode('utf-8'))
    port.chmod(mode)

def merge_entries(path, symbols, previous_seed_path):
    # Preserve entries discovered by upstream, but remove obsolete imported seeds when changing modes.
    previous = set(previous_seed_path.read_text().split()) if previous_seed_path.exists() else set()
    existing = {token for line in path.read_text().splitlines() for token in line.split('#',1)[0].split()} if path.exists() else set()
    def canon(token):
        prefix, sep, suffix = token.rpartition(':')
        try: return (prefix+':' if sep else '')+format(int(suffix,16),'x')
        except ValueError: raise B3Error(f'Invalid existing entry token: {token}')
    existing = {canon(t) for t in existing}; previous = {canon(t) for t in previous}
    seeds = {format(addr,'x') for addr in symbols}
    final = (existing-previous)|seeds
    write_atomic(path, ('\n'.join(sorted(final))+'\n').encode('ascii'))
    write_atomic(previous_seed_path, ('\n'.join(sorted(seeds))+'\n').encode('ascii'))
    return len(final)

def repo_path(kind): return ROOT/'upstream'/REPOS[kind][1]

def fetch_repo(kind):
    owner, name, marker = REPOS[kind]; dest = repo_path(kind)
    if (dest/marker).is_file(): return dest
    if dest.exists(): raise B3Error(f'Incomplete checkout: {dest}; move it aside and retry.')
    dest.parent.mkdir(parents=True,exist_ok=True)
    with tempfile.TemporaryDirectory(dir=dest.parent) as tmp:
        tmp = Path(tmp); zpath = tmp/'source.zip'; url=f'https://codeload.github.com/{owner}/{name}/zip/refs/heads/main'
        print(f'Fetching {owner}/{name} ...',flush=True)
        req = urllib.request.Request(url, headers={'User-Agent':'Budokai3RecompBuilder/0.1'})
        with urllib.request.urlopen(req, timeout=120) as r, zpath.open('wb') as f: shutil.copyfileobj(r,f)
        with zipfile.ZipFile(zpath) as z:
            for i in z.infolist():
                p = (tmp/i.filename).resolve()
                if not p.is_relative_to(tmp.resolve()): raise B3Error('Unsafe archive path')
            z.extractall(tmp)
            if os.name != 'nt':
                for i in z.infolist():
                    mode=(i.external_attr >> 16) & 0o777
                    target=tmp/i.filename
                    if target.is_file() and (mode & 0o111 or target.suffix == '.sh'):
                        target.chmod(target.stat().st_mode | (mode & 0o111) | (0o111 if target.suffix == '.sh' else 0))
        source = tmp/(name+'-main')
        if not (source/marker).is_file(): raise B3Error('Downloaded archive does not have expected structure')
        write_json(source/'.b3-source.json',{'url':url,'zip_sha256':file_sha(zpath)})
        source.rename(dest)
    return dest

def file_sha(path):
    h = hashlib.sha256()
    with path.open('rb') as f:
        for chunk in iter(lambda:f.read(1024*1024),b''): h.update(chunk)
    return h.hexdigest()

def run_logged(cmd, cwd, logfile, env=None):
    logfile.parent.mkdir(parents=True,exist_ok=True)
    print('Running:', subprocess.list2cmdline([str(x) for x in cmd]),flush=True)
    with logfile.open('w',encoding='utf-8') as f:
        f.write(subprocess.list2cmdline([str(x) for x in cmd])+'\n'); f.flush()
        with subprocess.Popen([str(x) for x in cmd],cwd=cwd,env=env,stdout=subprocess.PIPE,stderr=subprocess.STDOUT,
                              encoding='utf-8',errors='replace',bufsize=1) as p:
            try:
                for line in p.stdout:
                    print(line,end='',flush=True); f.write(line); f.flush()
            except KeyboardInterrupt:
                p.terminate(); raise
            rc=p.wait()
    if rc: raise B3Error(f'Process exited {rc}; see {logfile}')

def portable_env(native):
    env = os.environ.copy()
    if os.name == 'nt':
        base = native/'tools/portable'
        folders = ['llvm-mingw/bin','cmake/bin','ninja','python','mingit/cmd','mingit/usr/bin','busybox']
        # Upstream requires a consistent Clang/MinGW environment.
        for k in list(env):
            if k.upper() in {'CC','CXX','CFLAGS','CXXFLAGS','LDFLAGS','PYTHONHOME','PYTHONPATH','EMSDK','MSYSTEM','CMAKE_GENERATOR','CMAKE_TOOLCHAIN_FILE'} or k.upper().startswith('CMAKE_'): env.pop(k)
        env['PATH'] = os.pathsep.join([str(base/p) for p in folders]+[str(Path(os.environ['SystemRoot'])/'System32'),str(Path(os.environ['SystemRoot']))])
        bash=base/'mingit/usr/bin/bash.exe'
        if not bash.is_file(): raise B3Error('Portable toolchain missing; run Build.cmd')
    else: bash=shutil.which('bash') or 'bash'
    env.pop('PS2_PORT_STOP',None); env.pop('B3_ANALYSIS_ELF',None); env['PYTHONUTF8']='1'
    return str(bash),env

def game_paths(native):
    game=native/'games'/NAME; build=native/'build'/('native-'+NAME)
    return game,build,build/('ps2run.exe' if os.name=='nt' else 'ps2run')

def stage(native, decomp, iso, elf, named_only=False):
    game,_,_=game_paths(native); game.mkdir(parents=True,exist_ok=True)
    alias=game/'disc.iso'
    # Upstream reuses this path blindly. Remove only its local alias, never the input ISO.
    if alias.exists() or alias.is_symlink():
        if alias.resolve() == iso.resolve() or (alias.exists() and os.path.samefile(alias,iso)):
            pass
        else:
            # Do not discard a real independent ISO placed here by the user.
            if not alias.is_symlink() and alias.stat().st_nlink == 1:
                raise B3Error(f'Stale independent disc image at {alias}; move it aside manually.')
            alias.unlink()
    if iso.resolve() == alias.absolute(): raise B3Error('Use the original ISO beside the launcher, not the runtime cache')
    write_atomic(game/'core.elf',elf)
    symbols,report=collect_symbols(decomp,elf,named_only)
    report['merged_entries']=merge_entries(game/'entries.txt',symbols,game/'b3-imported-entries.txt')
    write_atomic(game/'b3-analysis.elf',make_analysis_elf(elf,symbols))
    write_json(game/'b3-symbols.json',report)
    tsv='address\tnames\tconfidence\tsources\n'+''.join(f"{r['address']}\t{'|'.join(r['names'])}\t{'|'.join(r['confidence'])}\t{'|'.join(r['sources'])}\n" for r in report['symbols'])
    write_atomic(game/'b3-symbols.tsv',tsv.encode('utf-8'))
    print(f"Decomp seeds: {report['named_map_addresses']} named-map addresses, {report['unique_entries']} total; {len(report['rejected'])} rejected outside EE text",flush=True)
    return game,report

def build(args):
    iso,elf=select_iso(ROOT,args.iso)
    native=fetch_repo('native'); decomp=fetch_repo('decomp')
    game,_,exe=game_paths(native)
    manifest=game/'b3-build.json'
    # A failed build must not masquerade as a successful one.
    manifest.unlink(missing_ok=True)
    game,report=stage(native,decomp,iso,elf,args.named_only)
    bash,env=portable_env(native); env['PS2_JOBS']=str(args.jobs)
    port=(native/'scripts/port.sh').read_text(encoding='utf-8')
    if 'core.elf' not in port or '--entries' not in port or '--native-only' not in port:
        raise B3Error('Upstream port.sh no longer exposes the verified core.elf / entries interface')
    if not args.raw_analysis:
        wire_analysis_input(native/'scripts/port.sh')
        env['B3_ANALYSIS_ELF']=(game/'b3-analysis.elf').as_posix()
    options=['--native-only']
    if args.fast: options+=['--no-explore']
    else: options+=['--frames',str(args.frames),'--rounds',str(args.rounds)]
    run_logged([bash,'scripts/port.sh',NAME,iso.as_posix(),*options],native,ROOT/'logs/build.log',env)
    if not exe.is_file(): raise B3Error('Build did not produce ps2run; see build.log')
    # Confirm upstream did not change the exact code input.
    check_elf((game/'core.elf').read_bytes())
    write_json(manifest,{'elf':check_elf(elf),'runner_sha256':file_sha(exe),'runner':str(exe.relative_to(native)),
                         'iso_filename':iso.name,'symbol_entries':report['unique_entries'], 'named_only':args.named_only,
                         'native_port_sha256':file_sha(native/'scripts/port.sh'),
                         'decomp_config_sha256':file_sha(decomp/'config/SLUS_209.98.yaml'), 'analysis_elf_sha256':file_sha(game/'b3-analysis.elf'),
                         'analysis_metadata_enabled':not args.raw_analysis,'explored':not args.fast,
                         'gameplay_verified':False})
    print(f'Build complete: {exe}\nUse Play.cmd (Windows) or ./play.sh (Linux).',flush=True)
    if args.play: play(args)

def play(args, smoke=False):
    iso,elf=select_iso(ROOT,args.iso); native=repo_path('native'); game,_,exe=game_paths(native)
    manifest=game/'b3-build.json'
    if not manifest.is_file() or not exe.is_file(): raise B3Error('No completed native build. Run Build.cmd first.')
    data=json.loads(manifest.read_text(encoding='utf-8'))
    if data['elf']['sha256']!=SHA256 or file_sha(exe)!=data['runner_sha256'] or (game/'core.elf').read_bytes()!=elf:
        raise B3Error('Built executable or core ELF differs from manifest; rebuild.')
    _,env=portable_env(native)
    # Explicit ISO argument uses the original adjacent disc, never a stale cached path.
    cmd=[exe,game/'core.elf','--disc',iso,'--game-dir',game,'--memcard',game/('b3-smoke.ps2' if smoke else 'budokai3-usa.ps2')]
    if smoke:
        shots=ROOT/'logs/smoke-frames'; shots.mkdir(parents=True,exist_ok=True)
        cmd+=['--frames',str(args.frames),'--frames-dir',shots,'--frame-every','60','--misses',ROOT/'logs/smoke-misses.txt']
    else: cmd+=['--window']
    run_logged(cmd,native,ROOT/'logs'/('smoke.log' if smoke else 'play.log'),env)
    if smoke: print('Smoke process completed; inspect screenshots and log for actual boot success.',flush=True)

def diagnose():
    native=repo_path('native'); game,_,_=game_paths(native); logdir=ROOT/'logs'
    logdir.mkdir(exist_ok=True)
    report_path=game/'b3-symbols.json'
    rows=json.loads(report_path.read_text(encoding='utf-8'))['symbols'] if report_path.is_file() else []
    lookup={int(r['address'],16):'|'.join(r['names']) for r in rows}; addresses=sorted(lookup)
    files=[logdir/'build.log',logdir/'play.log',logdir/'smoke.log',logdir/'smoke-misses.txt',game/'explore.log',game/'misses.txt',game/'b3-build.json',game/'b3-symbols.tsv']
    result=['Budokai 3 diagnostics (addresses are candidates, not confirmed call stacks).']
    for path in files[:6]:
        if not path.is_file(): continue
        result.append('\n'+path.name+':')
        with path.open(encoding='utf-8',errors='replace') as f:
            lines=deque((line.rstrip() for line in f if re.search(r'error|halt|miss|unsupported|invalid|exception|\bpc\b',line,re.I)),maxlen=40)
        for line in lines:
            result.append(line[:2000])
            for token in set(re.findall(r'\b(?:0x)?([0-9a-fA-F]{6,8})\b',line)):
                addr=int(token,16)
                if not CODE_LO<=addr<CODE_HI or not addresses: continue
                i=bisect_right(addresses,addr)-1
                if i>=0 and addr-addresses[i]<=0x200:
                    base=addresses[i]; result.append(f'  candidate guest address 0x{addr:08X}: {lookup[base]} +0x{addr-base:X}' + (' (nearest symbol, not a verified function extent)' if addr!=base else ' (exact entry)'))
    summary=logdir/'diagnostic.txt'; write_atomic(summary,('\n'.join(result)+'\n').encode('utf-8'))
    out=logdir/'diagnostics.zip'
    with zipfile.ZipFile(out,'w',zipfile.ZIP_DEFLATED) as z:
        for f in files+[summary]:
            if f.is_file(): z.write(f,('runtime/' if f.parent==game else 'logs/')+f.name)
    print(f'Diagnostics: {out}\nReview for personal paths before sharing. No ISO, ELF, RAM dumps, or memory cards are included.')

def main():
    p=argparse.ArgumentParser(description=__doc__); sub=p.add_subparsers(dest='action',required=True)
    for action in ('build','play','smoke','inspect','diagnose'):
        s=sub.add_parser(action); s.add_argument('--iso',type=Path)
        if action=='build':
            s.add_argument('--fast',action='store_true'); s.add_argument('--named-only',action='store_true'); s.add_argument('--raw-analysis',action='store_true'); s.add_argument('--jobs',type=int,default=min(6,os.cpu_count() or 1)); s.add_argument('--rounds',type=int,default=8); s.add_argument('--play',action='store_true')
        if action in ('build','smoke'): s.add_argument('--frames',type=int,default=3600 if action=='build' else 600)
    a=p.parse_args()
    for attr in ('jobs','rounds','frames'):
        if hasattr(a,attr) and getattr(a,attr)<1: p.error(f'--{attr} must be positive')
    try:
        if a.action=='build': build(a)
        elif a.action=='play': play(a)
        elif a.action=='smoke': play(a,True)
        elif a.action=='diagnose': diagnose()
        else:
            _,elf=select_iso(ROOT,a.iso); print(json.dumps(check_elf(elf),indent=2))
    except (B3Error,OSError,ValueError,KeyError,zipfile.BadZipFile) as e:
        print(f'ERROR: {e}',file=sys.stderr); return 1
    return 0
if __name__=='__main__': sys.exit(main())
