"""rx_gain.py - Shramko Analog FPV Link v0.2.0-alpha: set and restore the RX gain of the goggles' 5.8 GHz receiver
chips (RFIC register r25) through the control program's r32 / w32 verbs over adb. Volatile only: a power cycle of
the goggles brings the stock gain back. SPDX-License-Identifier: AGPL-3.0-or-later

The logic is the research script that ran on the goggles in drone windows 6 and 7 (10-11.12.2026), re-implemented
from AnalG3N sdr/s2_ap_hook.c l.317-536 (g3_rfic_spi_write/read, g3_rfic_scan_templates_once, g3_rfic_save_lut_once,
g3_set_rx_gain) at commit 0df2675, MIT licence. Credit: the OpenDJI (LAP87) and AnalG3N authors (see NOTICE.md).

usage: python rx_gain.py [--adb ADB] [--T DIR] [--C CLI] read | set N | restore | dji | selftest
  set N     N = 0..13 -> r25 0 2 4 6 8 14 15 16 17 18 19 20 22 23 (12 = stock 22). The release starts with 0.
  dji       in DJI digital mode (after the plain bring-up, or at stop): the firmware's own RX AGC owns the shadows
            and the live r25 (they vary within seconds), so they are printed as info only and never written; the
            LUT and gain templates of ours are written back only when not stock. Pass = LUT stock, no template ours.
  restore   (our mode only, before the plain bring-up) the stock values of firmware 01.00.1400 (read on the goggles 10.12.2026): LUT 0x16..0x06, shadows
            0x16 0x16, gain templates 0x2516/0x2d16, live SPI r25 0x16. No state file, so a later session (the
            stop script) restores the same way.
Writes, in AnalG3N's order: (1) the 17-word SHARERAM gain LUT (pointer at 0x7126c0e0, default 0x73002e34);
(2) the L1C DTCM current-gain shadows 0x7126c17c / 0x7126c180 (only if both <= 0x1f); (3) the L1C DTCM SPI sequencer
gain templates in 0x7125d000..0x7126c7c0 (r25 word 0x25NN with NN in the table above and r2d word 0x2d00|NN; the
0x2548 calibration templates are left alone); (4) the live SPI on both RFICs (CH0 0x52008800, CH1 0x52009000):
regs 0x7c=0, 0x25=r25, 0x2d=r25, 0x21=0x7d, 0x21=0x7c, 0x29=0x7d, 0x29=0x7c.
Read-back: the LUT words and an SPI read of reg 0x25 on both chips; the script prints the same three lines as the
research script and then one RESULT line.
Exit: 0 read-back OK, 2 usage, 3 read-back differs, 4 a write failed, 5 no reply from the goggles.
"""
import re
import subprocess
import sys

R25 = [0x00, 0x02, 0x04, 0x06, 0x08, 0x0e, 0x0f, 0x10, 0x11, 0x12, 0x13, 0x14, 0x16, 0x17]
STOCK = 0x16
LUTP, LUT_DEF, LUT_LEN = 0x7126c0e0, 0x73002e34, 17
STOCK_LUT = [STOCK - i for i in range(LUT_LEN)]
STOCK_SH = (0x16, 0x16)
SH = (0x7126c17c, 0x7126c180)
TPL0, TPL1 = 0x7125d000, 0x7126c7c0
CH = ((0x52008800, 0x00a42001), (0x52009000, 0x00a42021))
OPT = dict(adb='adb', T='/data/local/tmp/odji', C='./s2_usb3_ctl_b9', sim=None)


class WriteError(Exception):
    pass


class NoReply(Exception):
    pass


def cli(c):
    if c[0] == 'r32':
        return f'{OPT["C"]} r32 0x{c[1]:08x} {c[2]}'
    return f'{OPT["C"]} w32 0x{c[1]:08x} 0x{c[2]:08x} >/dev/null || f=$((f+1))'


def sh(calls):
    """Run CLI calls in one adb shell; returns stdout. Raises WriteError when a w32 failed, NoReply without reply."""
    if OPT['sim'] is not None:
        out = OPT['sim'].run(calls)
    else:
        line = f'cd {OPT["T"]} || exit 9; f=0; ' + '; '.join(cli(c) for c in calls) + '; echo WFAIL=$f'
        try:
            out = subprocess.run([OPT['adb'], 'shell', line], capture_output=True, text=True, timeout=120).stdout
        except (OSError, subprocess.TimeoutExpired) as e:
            raise NoReply(f'adb: {e}')
    m = re.search(r'WFAIL=(\d+)', out or '')
    if not m:
        raise NoReply('no reply line from the goggles (adb or the control program did not run)')
    if int(m.group(1)):
        raise WriteError(f'{m.group(1)} of {sum(1 for c in calls if c[0] == "w32")} writes in a batch failed')
    return out


def parse_r32(text):
    mem = {}
    for ln in text.splitlines():
        f = ln.split()
        if len(f) >= 2 and f[0].startswith('0x') and f[0].endswith(':'):
            a = int(f[0][:-1], 16)
            for j, v in enumerate(f[1:5]):
                mem[a + 4 * j] = int(v, 16)
    return mem


def r32(addr, n=1):
    mem = {}
    for a in range(addr, addr + 4 * n, 2048):
        mem.update(parse_r32(sh([('r32', a, min(512, (addr + 4 * n - a) // 4))])))
    return mem


def w32(a, v):
    return ('w32', a, v)


def spi_w(ch, reg, val):
    b, t = CH[ch]
    return [w32(b + 0x10, 0x780), w32(b + 0x14, ((reg & 0x7fff) << 8) | (val & 0xff)), w32(b + 0x1c, t), w32(b + 0x50, 2)]


def spi_r(ch, reg):
    b, t = CH[ch]
    out = sh([w32(b + 0x10, 0x00c00781), w32(b + 0x14, 0x8000 | ((reg & 0x7f) << 8)), w32(b + 0x1c, t),
              ('r32', b + 0x18, 1), w32(b + 0x50, 4), w32(b + 0x10, 0x780)])
    v = parse_r32(out).get(b + 0x18)
    return None if v is None else v & 0xff


def lut_addr():
    p = r32(LUTP).get(LUTP, 0)
    return p if 0x73000000 <= p <= 0x73017f00 and p & 3 == 0 else LUT_DEF


def scan_templates(mem):
    full, short = [], []
    g = lambda a: mem.get(a, -1)
    for a in range(TPL0, TPL1 + 4, 4):
        if g(a) != 0x217c:
            continue
        tail = g(a + 4) == 0x2801 and g(a + 8) == 0x297d and g(a + 12) == 0x297c and g(a + 16) == 0x0780
        if a >= TPL0 + 0x18 and g(a - 16) == 0x0780 and g(a - 12) == 0x7c00 and g(a - 8) == 0x2001 \
                and g(a - 4) == 0x217d and tail:
            full.append((a - 24, g(a - 24), g(a - 20)))
        elif tail:
            short.append(a)
    return full, short


def is_gain_tpl(o25, o2d):
    """A gain template: r25 word 0x25NN with NN a table value (stock 0x2516, or one we wrote) and r2d = 0x2d00|NN."""
    return o25 >> 8 == 0x25 and (o25 & 0xff) in R25 and o2d == 0x2d00 | (o25 & 0xff)


def patch_cmds(full, r25):
    c = []
    for a, o25, o2d in full:
        if is_gain_tpl(o25, o2d):
            c += [w32(a, 0x2500 | r25), w32(a + 4, 0x2d00 | r25)]
    return c


def live_cmds(r25):
    c = []
    for ch in (0, 1):
        for reg, val in ((0x7c, 0), (0x25, r25), (0x2d, r25), (0x21, 0x7d), (0x21, 0x7c), (0x29, 0x7d), (0x29, 0x7c)):
            c += spi_w(ch, reg, val)
    return c


def run_batches(c):
    """All writes in batches of 40; returns the number of failed batches (each batch is still tried)."""
    bad = 0
    for k in range(0, len(c), 40):
        try:
            sh(c[k:k + 40])
        except WriteError as e:
            print(f'write error: {e}')
            bad += 1
    return bad


def readback(r25=None, lut_want=None):
    """Print LUT, shadows, SPI r25 (the research format); with r25 given, return the list of differences."""
    la = lut_addr()
    lut = r32(la, LUT_LEN)
    s = r32(SH[0], 2)
    lv = [lut.get(la + 4 * i, -1) for i in range(LUT_LEN)]
    c0, c1 = spi_r(0, 0x25), spi_r(1, 0x25)
    print(f'LUT @0x{la:08x}: ' + ' '.join(f'{v:#x}' for v in lv))
    print(f'shadows 0x7126c17c/180: {s.get(SH[0], -1):#x} {s.get(SH[1], -1):#x}')
    print(f'SPI r25 CH0 {c0} CH1 {c1}   (stock 0x16 = {STOCK}; idx N -> r25 {R25})')
    if r25 is None:
        return []
    bad = []
    if (c0, c1) != (r25, r25):
        bad.append(f'SPI r25 CH0 {c0} CH1 {c1}, want {r25}')
    if lv != lut_want:
        bad.append(f'LUT {sum(1 for x, y in zip(lv, lut_want) if x != y)} of {LUT_LEN} words differ')
    return bad


def do_set(n):
    r25 = R25[n]
    la = lut_addr()
    full, short = scan_templates(r32(TPL0, (TPL1 - TPL0) // 4 + 1))
    s = r32(SH[0], 2)
    c = [w32(la + 4 * i, r25) for i in range(LUT_LEN)]
    if all(0 <= s.get(a, 99) <= 0x1f for a in SH):
        c += [w32(SH[0], r25), w32(SH[1], r25)]
    pc = patch_cmds(full, r25)
    c += pc + live_cmds(r25)
    print(f'set idx {n} r25 {r25:#x}: templates full {len(full)} (patched {len(pc) // 2}) short {len(short)}, '
          f'{len(c)} w32')
    for k in range(0, len(c), 40):
        sh(c[k:k + 40])              # the first failed batch stops the set (the caller restores)
    return readback(r25, [r25] * LUT_LEN)


def ours(full):
    """Gain templates that still carry a value of ours (0x25NN with NN != 0x16)."""
    return [(a, o25, o2d) for a, o25, o2d in full if is_gain_tpl(o25, o2d) and o25 != 0x2500 | STOCK]


def do_dji():
    """DJI digital mode (after the plain bring-up, or at stop): the firmware's own RX AGC owns the shadows and the live
    r25, so they are read as info only and never written. Only the LUT (at the pointer it reads now) and gain
    templates of ours are written, and only when they are not stock. Pass = LUT stock and no template of ours."""
    la = lut_addr()
    lut = r32(la, LUT_LEN)
    lv = [lut.get(la + 4 * i, -1) for i in range(LUT_LEN)]
    full, _ = scan_templates(r32(TPL0, (TPL1 - TPL0) // 4 + 1))
    mine = ours(full)
    c = [w32(la + 4 * i, v) for i, v in enumerate(STOCK_LUT)] if lv != STOCK_LUT else []
    for a, _, _ in mine:
        c += [w32(a, 0x2500 | STOCK), w32(a + 4, 0x2d00 | STOCK)]
    ngain = sum(1 for _, o25, o2d in full if is_gain_tpl(o25, o2d))
    print(f'dji: LUT @0x{la:08x} {"stock" if lv == STOCK_LUT else "NOT stock"}, gain templates {ngain} '
          f'(ours {len(mine)}), {len(c)} w32')
    bad = run_batches(c) if c else 0
    if c:                            # something was written: read both again
        la = lut_addr()
        lut = r32(la, LUT_LEN)
        lv = [lut.get(la + 4 * i, -1) for i in range(LUT_LEN)]
        mine = ours(scan_templates(r32(TPL0, (TPL1 - TPL0) // 4 + 1))[0])
    s = r32(SH[0], 2)
    c0, c1 = spi_r(0, 0x25), spi_r(1, 0x25)
    print(f'LUT @0x{la:08x}: ' + ' '.join(f'{v:#x}' for v in lv))
    print(f'shadows 0x7126c17c/180: {s.get(SH[0], -1):#x} {s.get(SH[1], -1):#x}   (firmware AGC, varies; info only)')
    print(f'SPI r25 CH0 {c0} CH1 {c1}   (firmware AGC, varies; info only)')
    print(f'dji check: LUT {"stock" if lv == STOCK_LUT else "NOT stock"}, our gain templates {len(mine)}')
    diff = []
    if lv != STOCK_LUT:
        diff.append(f'LUT {sum(1 for x, y in zip(lv, STOCK_LUT) if x != y)} of {LUT_LEN} words not stock')
    if mine:
        diff.append(f'{len(mine)} gain templates still ours')
    if bad:
        raise WriteError(f'{bad} write batch(es) failed in DJI mode' + (f'; {"; ".join(diff)}' if diff else ''))
    return diff


def do_restore():
    la = lut_addr()
    full, short = scan_templates(r32(TPL0, (TPL1 - TPL0) // 4 + 1))
    pc = []
    for a, _, _ in ours(full):
        pc += [w32(a, 0x2500 | STOCK), w32(a + 4, 0x2d00 | STOCK)]
    c = [w32(la + 4 * i, v) for i, v in enumerate(STOCK_LUT)] + [w32(SH[0], STOCK_SH[0]), w32(SH[1], STOCK_SH[1])]
    c += pc + live_cmds(STOCK)
    print(f'restore: LUT, shadows, templates full {len(full)} (back to 0x2516: {len(pc) // 2}) short {len(short)}, '
          f'{len(c)} w32')
    bad = run_batches(c)
    diff = readback(STOCK, STOCK_LUT)
    if bad:
        raise WriteError(f'{bad} write batch(es) failed during the restore' + (f'; {"; ".join(diff)}' if diff else ''))
    return diff


class Sim:
    """Offline goggles for the selftest: memory words, two RFICs with SPI registers, optional faults."""
    def __init__(self, mem, fail_w=False, stuck=None, agc=False, ro_lut=False):
        self.mem, self.fail_w, self.stuck, self.agc, self.ro_lut = dict(mem), fail_w, stuck, agc, ro_lut
        self.spi = [{0x25: STOCK}, {0x25: STOCK}]
        self.n, self.writes = 0, []

    def rd(self, a):
        self.n += 1
        if self.agc and a in SH:                     # DJI mode: the firmware AGC moves the shadows and r25
            return (0x6, 0x28, 0x48)[self.n % 3]
        for ch, (b, _) in enumerate(CH):
            if a == b + 0x18:
                if self.agc:
                    return (6, 8, 40, 22)[self.n % 4]
                return self.spi[ch].get((self.mem.get(b + 0x14, 0) >> 8) & 0x7f, 0)
        return self.mem.get(a, 0)

    def run(self, calls):
        out, f = [], 0
        for c in calls:
            if c[0] == 'r32':
                for k in range(0, c[2], 4):
                    out.append(f'0x{c[1] + 4 * k:08x}: ' + ' '.join(f'{self.rd(c[1] + 4 * (k + j)):08x}'
                                                                   for j in range(min(4, c[2] - k))))
                continue
            if self.fail_w:
                f += 1
                continue
            a, v = c[1], c[2]
            self.writes.append((a, v))
            if self.ro_lut and LUT_DEF <= a < LUT_DEF + 4 * LUT_LEN:
                continue
            self.mem[a] = v
            for ch, (b, _) in enumerate(CH):
                if a == b + 0x50 and v == 2:
                    w = self.mem.get(b + 0x14, 0)
                    reg = (w >> 8) & 0x7fff
                    self.spi[ch][reg] = self.stuck if (self.stuck is not None and reg == 0x25) else w & 0xff
        out.append(f'WFAIL={f}')
        return '\n'.join(out)


def sim_goggles(**kw):
    mem = {LUTP: LUT_DEF}
    mem.update({LUT_DEF + 4 * i: v for i, v in enumerate(STOCK_LUT)})
    mem.update({SH[0]: 0x16, SH[1]: 0x16})
    full_seq = lambda o25: [o25, 0x2d00 | (o25 & 0xff), 0x0780, 0x7c00, 0x2001, 0x217d, 0x217c, 0x2801, 0x297d,
                            0x297c, 0x0780]
    for base, o25 in ((TPL0 + 0x100, 0x2516), (TPL0 + 0x200, 0x2516), (TPL0 + 0x400, 0x2548), (TPL0 + 0x600, 0x4100)):
        mem.update({base + 4 * j: v for j, v in enumerate(full_seq(o25))})
    if mem[TPL0 + 0x600] == 0x4100:
        mem[TPL0 + 0x604] = 0x2d16
    mem.update({TPL0 + 0x800 + 4 * j: v for j, v in enumerate([0x217c, 0x2801, 0x297d, 0x297c, 0x0780])})
    return Sim(mem, **kw)


def selftest():
    res = []
    def check(name, ok):
        res.append(ok)
        print(f'  {"PASS" if ok else "FAIL"} {name}')
    g = sim_goggles()
    full, short = scan_templates(r32_sim(g))
    check('template scan: 4 full, 1 short', len(full) == 4 and short == [TPL0 + 0x800])
    check('gain templates: the two 0x2516 only', [a for a, o25, o2d in full if is_gain_tpl(o25, o2d)]
          == [TPL0 + 0x100, TPL0 + 0x200])
    check('live SPI: 56 writes', len(live_cmds(0)) == 56)
    OPT['sim'] = g
    check('set 0: read-back OK', do_set(0) == [])
    check('set 0: LUT 0, templates 0x2500/0x2d00, SPI 0/0, calibration 0x2548 kept',
          all(g.mem[LUT_DEF + 4 * i] == 0 for i in range(LUT_LEN)) and g.mem[TPL0 + 0x100] == 0x2500
          and g.mem[TPL0 + 0x104] == 0x2d00 and g.mem[TPL0 + 0x400] == 0x2548 and g.mem[TPL0 + 0x600] == 0x4100
          and [s[0x25] for s in g.spi] == [0, 0])
    check('set 5 after 0 (a crashed session): templates follow', do_set(5) == [] and g.mem[TPL0 + 0x200] == 0x250e)
    check('restore without a state file: read-back OK', do_restore() == [])
    check('restore: LUT stock, templates 0x2516/0x2d16, shadows 0x16, SPI 22/22',
          [g.mem[LUT_DEF + 4 * i] for i in range(LUT_LEN)] == STOCK_LUT and g.mem[TPL0 + 0x100] == 0x2516
          and g.mem[TPL0 + 0x204] == 0x2d16 and g.mem[SH[0]] == 0x16 and [s[0x25] for s in g.spi] == [22, 22])
    g = sim_goggles()
    OPT['sim'] = g
    do_set(0)
    g.agc, g.writes = True, []
    check('DJI mode after a lost session (LUT 0, templates ours): dji restores them, passes', do_dji() == [])
    frame = lambda w: any(a == b + 0x50 and v == 2 for b, _ in CH for a, v in w)   # an SPI write frame
    check('DJI mode: no shadow write, no SPI write frame; LUT and templates stock again',
          not any(a in SH for a, _ in g.writes) and not frame(g.writes) and g.mem[TPL0 + 0x100] == 0x2516
          and [g.mem[LUT_DEF + 4 * i] for i in range(LUT_LEN)] == STOCK_LUT)
    g.writes = []
    spi_ctl = {b + o for b, _ in CH for o in (0x10, 0x14, 0x1c, 0x50)}
    check('DJI mode, all stock, AGC varies: passes, only the SPI read transactions written', do_dji() == []
          and all(a in spi_ctl for a, _ in g.writes) and not frame(g.writes))
    g = sim_goggles(ro_lut=True)
    OPT['sim'] = g
    do_set(0)
    g.agc = True
    g.mem.update({LUT_DEF + 4 * i: 0 for i in range(LUT_LEN)})
    check('DJI mode, LUT stays 0: dji fails', do_dji() != [])
    OPT['sim'] = sim_goggles(stuck=STOCK)
    check('fault: SPI stays 22 -> set read-back differs', do_set(0) != [])
    OPT['sim'] = sim_goggles(fail_w=True)
    try:
        do_set(0)
        check('fault: write error -> WriteError', False)
    except WriteError:
        check('fault: write error -> WriteError', True)
    OPT['sim'] = sim_goggles(fail_w=True)
    try:
        do_restore()
        check('fault: write error in restore -> WriteError', False)
    except WriteError:
        check('fault: write error in restore -> WriteError', True)
    OPT['sim'] = None
    print(f'SELFTEST {"PASS" if all(res) else "FAIL"} {sum(res)}/{len(res)}')
    return 0 if all(res) else 1


def r32_sim(g):
    OPT['sim'] = g
    try:
        return r32(TPL0, (TPL1 - TPL0) // 4 + 1)
    finally:
        OPT['sim'] = None


def main():
    a = sys.argv[1:]
    args = []
    i = 0
    while i < len(a):
        if a[i] in ('--adb', '--T', '--C') and i + 1 < len(a):
            OPT[a[i][2:]] = a[i + 1]
            i += 2
        else:
            args.append(a[i])
            i += 1
    if args[:1] == ['selftest']:
        return selftest()
    try:
        if args[:1] == ['read']:
            readback()
            print('RESULT READ')
            return 0
        if args[:1] == ['set'] and len(args) == 2 and args[1].isdigit() and 0 <= int(args[1]) <= 13:
            bad = do_set(int(args[1]))
        elif args[:1] == ['restore'] and len(args) == 1:
            bad = do_restore()
        elif args[:1] == ['dji'] and len(args) == 1:
            bad = do_dji()
            if bad:
                print('RESULT DJI FAIL: ' + '; '.join(bad))
                return 3
        else:
            print(__doc__)
            return 2
    except WriteError as e:
        print(f'RESULT WRITE ERROR: {e}')
        return 4
    except NoReply as e:
        print(f'RESULT NO REPLY: {e}')
        return 5
    print('RESULT OK' if not bad else 'RESULT READBACK FAIL: ' + '; '.join(bad))
    return 0 if not bad else 3


if __name__ == '__main__':
    sys.exit(main())
