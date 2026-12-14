"""Tests use the user-supplied ELF in a synthetic ISO; no actual game assets."""
import contextlib
import importlib.util
import io
import json
import os
from pathlib import Path
import struct
import tempfile
import unittest
from unittest.mock import patch
from types import SimpleNamespace

spec=importlib.util.spec_from_file_location('b3',Path(__file__).resolve().parents[1]/'tools/b3.py')
b3=importlib.util.module_from_spec(spec); spec.loader.exec_module(b3)
ELF_PATH=Path(os.environ.get('B3_TEST_ELF',Path(__file__).resolve().parents[1]/b3.ELF_NAME))

def dual(n): return struct.pack('<I',n)+struct.pack('>I',n)
def rec(name,lba,length,flags=0):
    name=name if isinstance(name,bytes) else name.encode('ascii'); size=33+len(name)+(len(name)%2==0)
    r=bytearray(size); r[0]=size; r[2:10]=dual(lba); r[10:18]=dual(length); r[25]=flags
    r[28:32]=b'\x01\x00\x00\x01'; r[32]=len(name); r[33:33+len(name)]=name
    return bytes(r)

def make_iso(path,elf,boot=b'BOOT2 = cdrom0:\\SLUS_209.98;1\r\nVER = 1.00\r\nVMODE = NTSC\r\n'):
    total=22+(len(elf)+2047)//2048
    raw=bytearray(total*2048); pvd=memoryview(raw)[16*2048:17*2048]
    pvd[:7]=b'\x01CD001\x01'; pvd[80:88]=dual(total); pvd[128:132]=b'\x00\x08\x08\x00'
    root=rec(b'\0',20,2048,2); pvd[156:156+len(root)]=root
    raw[17*2048:17*2048+7]=b'\xffCD001\x01'
    directory=root+rec(b'\x01',20,2048,2)+rec('SYSTEM.CNF;1',21,len(boot))+rec('SLUS_209.98;1',22,len(elf))
    raw[20*2048:20*2048+len(directory)]=directory; raw[21*2048:21*2048+len(boot)]=boot; raw[22*2048:22*2048+len(elf)]=elf
    path.write_bytes(raw)

def make_decomp(root):
    config=root/'config'; config.mkdir(parents=True); (config/'symbols').mkdir()
    (config/'SLUS_209.98.yaml').write_text('options:\n  symbol_addrs_path:\n    - config/symbol_addrs.txt\n    - config/symbols/battle.txt\n  section_order: []\n')
    (config/'symbol_addrs.txt').write_text('_start = 0x00100008; // type:func\nmain = 0x0014E4B0; // type:func\nnot_code = 0x00470000; // type:func\ndata = 0x00100230; // size:4\n')
    (config/'symbols/battle.txt').write_text('BtlBg_TaskMain = 0x001F97A0; // type:func guess\nfunc_001A83D0 = 0x001A83D0; // type:func\nbad = 0x00100009; // type:func\n')
    src=root/'src'; src.mkdir(); (src/'battle.c').write_text('extern void func_001A83F0(void);\nINCLUDE_ASM("asm/nonmatchings/battle", func_001A84B0);\n// func_001A8630();\nconst char *s = "func_001A8630()";\n')

@unittest.skipUnless(ELF_PATH.is_file(),'provide B3_TEST_ELF=path to exact USA executable')
class Tests(unittest.TestCase):
    def setUp(self):
        self.elf=ELF_PATH.read_bytes(); self.tmp=tempfile.TemporaryDirectory(); self.root=Path(self.tmp.name)
    def tearDown(self): self.tmp.cleanup()
    def test_real_elf(self):
        self.assertEqual(b3.check_elf(self.elf)['entry'],'0x100008')
    def test_wrong_elf(self):
        with self.assertRaises(b3.B3Error): b3.check_elf(self.elf[:-1]+bytes([self.elf[-1]^1]))
    def test_iso(self):
        path=self.root/'Budokai 3 [USA].iso'; make_iso(path,self.elf)
        with b3.ISO(path) as iso: self.assertEqual(iso.boot(),self.elf)
        self.assertEqual(b3.select_iso(self.root)[0],path)
    def test_wrong_boot(self):
        path=self.root/'wrong.iso'; make_iso(path,self.elf,b'BOOT2 = cdrom0:\\SLUS_999.99;1\r\n')
        with self.assertRaises(b3.B3Error): b3.select_iso(self.root)
    def test_wrong_disc_revision(self):
        path=self.root/'wrong.iso'; make_iso(path,self.elf[:-1]+bytes([self.elf[-1]^1]))
        with self.assertRaises(b3.B3Error): b3.select_iso(self.root)
    def test_wrong_loose_elf(self):
        make_iso(self.root/'game.iso',self.elf); (self.root/b3.ELF_NAME).write_bytes(b'bad')
        with self.assertRaises(b3.B3Error): b3.select_iso(self.root)
    def test_multiple_isos(self):
        make_iso(self.root/'one.iso',self.elf); make_iso(self.root/'two.iso',self.elf)
        with self.assertRaises(b3.B3Error): b3.select_iso(self.root)
        self.assertEqual(b3.select_iso(self.root,self.root/'two.iso')[0].name,'two.iso')
    def test_corrupted_extent(self):
        path=self.root/'game.iso'; make_iso(path,self.elf)
        with path.open('r+b') as f: f.truncate(path.stat().st_size-2048)
        with self.assertRaises(b3.B3Error): b3.select_iso(self.root)
    def test_import(self):
        decomp=self.root/'decomp'; make_decomp(decomp)
        sym,report=b3.collect_symbols(decomp,self.elf)
        self.assertEqual(set(sym),{0x100008,0x14e4b0,0x1f97a0,0x1a83d0,0x1a83f0,0x1a84b0})
        self.assertEqual(report['named_map_addresses'],4); self.assertEqual(len(report['rejected']),2)
        sym2,_=b3.collect_symbols(decomp,self.elf,True); self.assertEqual(len(sym2),4)
    def test_analysis_elf(self):
        decomp=self.root/'decomp'; make_decomp(decomp)
        symbols,_=b3.collect_symbols(decomp,self.elf)
        data=b3.make_analysis_elf(self.elf,symbols)
        self.assertEqual(data[52:0x370280],self.elf[52:0x370280])
        shoff=struct.unpack_from('<I',data,32)[0]
        sections=[struct.unpack_from('<10I',data,shoff+40*i) for i in range(7)]
        self.assertEqual(sections[1][3:6],(b3.CODE_LO,0x80,b3.CODE_HI-b3.CODE_LO))
        sym=sections[5]; strings=sections[4]
        self.assertEqual(sym[5],16*(1+len(symbols)))
        read_names={}
        for i in range(1,sym[5]//16):
            name,addr,_,info,_,shndx=struct.unpack_from('<IIIBBH',data,sym[4]+16*i)
            self.assertEqual((info,shndx),(0x12,1)); at=strings[4]+name
            read_names[addr]=data[at:data.index(b'\0',at)].decode()
        self.assertEqual(read_names[0x1f97a0],'BtlBg_TaskMain')
        self.assertEqual(set(read_names),set(symbols))
    def test_patch_idempotent(self):
        p=self.root/'port.sh'; p.write_text(b3.PORT_ANCHOR+' x\n')
        b3.wire_analysis_input(p); first=p.read_bytes(); b3.wire_analysis_input(p)
        self.assertEqual(first,p.read_bytes()); self.assertIn(b3.PORT_REPLACEMENT,p.read_text())
        p.write_text('unknown interface')
        with self.assertRaises(b3.B3Error): b3.wire_analysis_input(p)
    def test_entries_merge(self):
        p=self.root/'entries.txt'; prev=self.root/'imported.txt'; p.write_text('100008\nprog_overlay:ABC\n0014e4b0\n'); prev.write_text('14e4b0\n')
        b3.merge_entries(p,{0x100008,0x1a83d0},prev)
        self.assertEqual(set(p.read_text().split()),{'100008','1a83d0','prog_overlay:abc'})
        b3.merge_entries(p,{0x100008},prev)
        self.assertEqual(set(p.read_text().split()),{'100008','prog_overlay:abc'})
    @unittest.skipIf(os.name=='nt','mock is a POSIX shell, not a native Windows build')
    def test_end_to_end_mock(self):
        # Test the actual orchestration with stub external processes, not PS2 execution.
        with patch.object(b3,'ROOT',self.root):
            native=b3.repo_path('native'); decomp=b3.repo_path('decomp'); make_decomp(decomp)
            (native/'scripts').mkdir(parents=True); port=native/'scripts/port.sh'
            port.write_text('''#!/usr/bin/env bash
set -eu
# verified interface: core.elf --entries --native-only
tools="$PWD/mock-tools"; elf="games/$1/core.elf"
"$tools/eerecomp" "$elf" --entries "games/$1/entries.txt"
[ "$1" = budokai3-usa ]; [ -f games/$1/core.elf ]; [ -s games/$1/entries.txt ]; [ -f "$2" ]
[ "$3" = --native-only ]; [ "$4" = --no-explore ]
mkdir -p build/native-$1
cat > build/native-$1/ps2run <<'EOF'
#!/usr/bin/env bash
set -eu
[ -f "$1" ]; [ "$2" = --disc ]; [ -f "$3" ]; [ "$4" = --game-dir ]; [ "$6" = --memcard ]; [ "$8" = --window ]
echo MOCK_RUNNER_OK
EOF
chmod +x build/native-$1/ps2run
''')
            translator=native/'mock-tools/eerecomp'; translator.parent.mkdir()
            translator.write_text('#!/usr/bin/env bash\nset -eu\n[[ "$1" = */b3-analysis.elf ]]; [ -f "$1" ]; [ "$2" = --entries ]; [ -s "$3" ]\n')
            translator.chmod(0o755)
            iso=self.root/'Budokai 3 [USA].iso'; make_iso(iso,self.elf)
            args=SimpleNamespace(iso=None,named_only=False,fast=True,raw_analysis=False,jobs=2,frames=600,rounds=1,play=True)
            with contextlib.redirect_stdout(io.StringIO()): b3.build(args)
            game,_,exe=b3.game_paths(native); self.assertTrue(exe.exists())
            m=json.loads((game/'b3-build.json').read_text()); self.assertEqual(m['symbol_entries'],6); self.assertFalse(m['gameplay_verified'])
            self.assertIn('MOCK_RUNNER_OK',(self.root/'logs/play.log').read_text())
            self.assertEqual((game/'core.elf').read_bytes(),self.elf)
            self.assertIn('1a84b0',(game/'entries.txt').read_text())

if __name__=='__main__': unittest.main(verbosity=2)
