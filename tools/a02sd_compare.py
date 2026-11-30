#!/usr/bin/env python3
"""Compare a stock AArch64 U-Boot image against a built u-boot.bin.

Usage:
    python3 tools/a02sd_compare.py <stock.bin> <u-boot.bin> <System.map> <out.json>

The stock image of TAB-A02-SD is a raw u-boot.bin (load address 0x09000000,
valid length 530856 bytes).  Reports, per build function:

  * function-level masked / exact instruction match
  * overall masked / exact match over all build functions
  * how many bytes of the stock .text are covered by matched functions

Masking: PC-relative immediates (B/BL, B.cond, CBZ/CBNZ, TBZ/TBNZ, ADR/ADRP,
LDR literal) and the low 12 bits of ADD instructions that derive a literal
address from a preceding ADRP.  "exact" is raw 32-bit word equality.


Improvement over analyze.py: every build function keeps several candidate
locations in the stock image, and a monotonic (order-preserving,
non-overlapping) chain is selected by dynamic programming.  This removes most
of the mis-anchoring that plain best-score matching shows for small functions
whose prologue appears in several places.

Measurements per function:
  masked  -- PC-relative immediates masked (B/BL, B.cond, CBZ/CBNZ, TBZ/TBNZ,
             ADR/ADRP, LDR literal), everything else compared bit-exactly
  exact   -- raw 32-bit word equality
"""
import sys, struct, json, collections

BASE = 0x09000000
K = 8


def mask(w):
    op = w >> 26
    if op in (0b000101, 0b100101):          # B, BL
        return w & 0xFC000000
    if (w & 0xFF000010) == 0x54000000:      # B.cond
        return w & 0xFF00001F
    if (w & 0x7E000000) == 0x34000000:      # CBZ/CBNZ
        return w & 0xFF00001F
    if (w & 0x7E000000) == 0x36000000:      # TBZ/TBNZ
        return w & 0xFFF8001F
    if (w & 0x1F000000) == 0x10000000:      # ADR/ADRP
        return w & 0x9F00001F
    if (w & 0x3B000000) == 0x18000000:      # LDR/PRFM literal
        return w & 0xFF00001F
    return w


def is_adrp(w):
    return (w & 0x9F000000) == 0x90000000


def is_add_imm(w):
    # ADD (immediate), 64/32-bit: sf 0 0 100010 sh imm12 Rn Rd
    return (w & 0x7F000000) == 0x11000000


def rd_of(w):
    return w & 0x1F


def rn_of(w):
    return (w >> 5) & 0x1F


def mask_words(raw):
    """Mask PC-relative fields and the low 12 bits of ADD instructions that
    build a literal address from a preceding ADRP.  Addresses of strings and
    tables move between builds, while the code that references them does not."""
    out = []
    adrp = set()
    for w in raw:
        if is_adrp(w):
            m = w & 0x9F00001F
            adrp.add(rd_of(w))
        elif is_add_imm(w) and rn_of(w) in adrp:
            m = w & ~0x003FFC00
            if rd_of(w) not in adrp:
                adrp.discard(rn_of(w))
        else:
            m = mask(w)
            r = rd_of(w)
            # any other write to the register invalidates the ADRP base
            if r in adrp and not (is_add_imm(w) and rn_of(w) in adrp):
                adrp.discard(r)
        out.append(m & 0xFFFFFFFF)
    return out


def words(data, off, n):
    return list(struct.unpack_from('<%dI' % n, data, off))


def load_syms(mapfile):
    syms = []
    for line in open(mapfile):
        p = line.split()
        if len(p) < 3:
            continue
        try:
            a = int(p[0], 16)
        except ValueError:
            continue
        if p[1] not in ('t', 'T'):
            continue
        syms.append((a, p[2]))
    syms.sort()
    out = []
    for i, (a, n) in enumerate(syms):
        nxt = syms[i + 1][0] if i + 1 < len(syms) else a
        size = nxt - a
        if size <= 0:
            continue
        out.append((a, size, n))
    return out


class Img:
    def __init__(self, data, end_off):
        self.d = data
        self.n = end_off // 4
        self.raw = words(data, 0, self.n)
        self.msk = mask_words(self.raw)


def build_index(img, k=K):
    idx = collections.defaultdict(list)
    W = img.msk
    for i in range(0, len(W) - k + 1):
        idx[tuple(W[i:i + k])].append(i)
    return idx


def candidates(simg, idx, fmsk, fraw):
    """Return list of (stock_instr_start, masked, exact, compared)."""
    n = len(fmsk)
    votes = collections.Counter()
    positions = [0]
    if n > 16:
        positions.append(8)
    if n > 32:
        positions.append(n // 2 - K // 2)
    if n > 64:
        positions.append(n - K)
    for pos in positions:
        if pos < 0 or pos + K > n:
            continue
        lst = idx.get(tuple(fmsk[pos:pos + K]))
        if lst and len(lst) <= 16:
            for s in lst:
                votes[s - pos] += 1
    if not votes:
        key = tuple(fmsk[:4])
        if len(key) == 4:
            for s in range(0, simg.n - 4):
                if tuple(simg.msk[s:s + 4]) == key:
                    votes[s] += 1
                    if len(votes) > 16:
                        break
    out = []
    for s, v in votes.most_common(24):
        if s < 0 or s + 4 > simg.n:
            continue
        m = min(n, simg.n - s)
        sm = simg.msk[s:s + m]
        sr = simg.raw[s:s + m]
        me = sum(1 for a, b in zip(sm, fmsk[:m]) if a == b)
        ee = sum(1 for a, b in zip(sr, fraw[:m]) if a == b)
        score = me / m
        if score >= 0.40:
            out.append((s, score, ee / m, m))
    # de-duplicate by start, keep best
    best = {}
    for c in out:
        if c[0] not in best or c[1] > best[c[0]][1]:
            best[c[0]] = c
    lst = sorted(best.values(), key=lambda c: -(c[1] * c[3]))
    return lst[:8]


def select_chain(funcs, n_instr):
    """DP over functions in build order, maximising matched instructions with
    strictly increasing, non-overlapping stock ranges (Fenwick prefix max)."""
    N = n_instr + 2
    tree = [(0.0, -1, -1)] * (N + 1)

    def upd(i, val):
        i += 1
        while i <= N:
            if val[0] > tree[i][0]:
                tree[i] = val
            i += i & -i

    def qry(i):
        best = (0.0, -1, -1)
        i += 1
        while i > 0:
            if tree[i][0] > best[0]:
                best = tree[i]
            i -= i & -i
        return best

    dp = []
    for i, f in enumerate(funcs):
        row = []
        for c in f['cands']:
            s, score, exact, m = c
            pv, pi, pc = qry(s - 1)
            row.append((pv + score * m, pi, pc))
        dp.append(row)
        for ci, c in enumerate(f['cands']):
            upd(c[0] + c[3] - 1, (row[ci][0], i, ci))
    bi, bc, bv = -1, -1, -1.0
    for i, row in enumerate(dp):
        for ci, (val, _, _) in enumerate(row):
            if val > bv:
                bi, bc, bv = i, ci, val
    chain = []
    while bi >= 0:
        chain.append((bi, bc))
        _, bi, bc = dp[bi][bc]
    chain.reverse()
    return chain


def main(stock_path, build_path, build_map, out_json):
    sd = open(stock_path, 'rb').read()
    bd = open(build_path, 'rb').read()
    end = struct.unpack_from('<Q', sd, 0x10)[0]
    simg = Img(sd, end)
    bimg = Img(bd, len(bd) // 4 * 4)
    idx = build_index(simg)
    syms = load_syms(build_map)

    funcs = []
    for a, size, name in syms:
        off = a - BASE
        if off < 0 or off + size > len(bd):
            continue
        if size < 16:
            continue
        n = size // 4
        fraw = bimg.raw[off // 4: off // 4 + n]
        fmsk = mask_words(fraw)
        cands = candidates(simg, idx, fmsk, fraw)
        if not cands:
            continue
        funcs.append(dict(name=name, addr=a, size=size, cands=cands))

    chain = select_chain(funcs, simg.n)
    chosen = {}
    for fi, ci in chain:
        f = funcs[fi]
        s, score, exact, m = f['cands'][ci]
        chosen[f['name']] = dict(name=f['name'], addr=hex(f['addr']), size=f['size'],
                                 stock_off=hex(s * 4), stock_addr=hex(BASE + s * 4),
                                 matched_instr=m, masked=score, exact=exact)

    # statistics
    tot = sum(f['size'] // 4 for f in funcs)
    located = sum(c['matched_instr'] for c in chosen.values())
    wm = sum(c['masked'] * c['matched_instr'] for c in chosen.values())
    we = sum(c['exact'] * c['matched_instr'] for c in chosen.values())
    covered = bytearray(end)
    for c in chosen.values():
        s = int(c['stock_off'], 16)
        for i in range(s, min(end, s + 4 * c['matched_instr'])):
            covered[i] = 1
    cov = sum(covered)

    out = dict(stock=stock_path, build=build_path, stock_end=hex(end),
               build_size=len(bd), n_funcs=len(funcs), chain_funcs=len(chosen),
               build_text_instr=tot, located_instr=located,
               overall_masked=wm / tot if tot else 0,
               overall_exact=we / tot if tot else 0,
               within_masked=wm / located if located else 0,
               within_exact=we / located if located else 0,
               stock_covered_bytes=cov, stock_valid_bytes=end,
               stock_coverage=cov / end, funcs=list(chosen.values()))
    json.dump(out, open(out_json, 'w'), indent=1)
    print('functions with candidates %d, chain %d' % (len(funcs), len(chosen)))
    print('build text instr %d, located %d (%.1f%%)' % (tot, located, 100.0 * located / tot))
    print('overall masked %.2f%% exact %.2f%%' % (100.0 * wm / tot, 100.0 * we / tot))
    print('within chain: masked %.2f%% exact %.2f%%' % (100.0 * wm / located, 100.0 * we / located))
    print('stock image covered %d / %d = %.2f%%' % (cov, end, 100.0 * cov / end))


if __name__ == '__main__':
    main(*sys.argv[1:5])
