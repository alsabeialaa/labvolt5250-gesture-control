"""Python port of OIKS Go_Cart_Robot.m (analytic / hybrid analytic) and evalfis (Mamdani), run on the saved targets."""
import numpy as np, scipy.io as sio, re

def trimf(x, a, b, c):
    x = np.asarray(x, float)
    left = np.where(b > a, (x - a) / (b - a if b != a else 1), (x >= b).astype(float))
    right = np.where(c > b, (c - x) / (c - b if c != b else 1), (x <= b).astype(float))
    return np.clip(np.minimum(left, right), 0, 1)

def readfis(path):
    t = open(path).read()
    sec = {}
    for name, body in re.findall(r"\[(\w+)\]\n(.*?)(?=\n\[|\Z)", t, re.S):
        sec[name] = body
    def io(body):
        rng = [float(v) for v in re.search(r"Range=\[(.*?)\]", body).group(1).split()]
        mfs = [[float(v) for v in p.split()] for p in re.findall(r"'trimf',\[(.*?)\]", body)]
        return rng, mfs
    ins = [io(sec[k]) for k in sorted(k for k in sec if k.startswith('Input'))]
    outs = [io(sec[k]) for k in sorted(k for k in sec if k.startswith('Output'))]
    rules = []
    for line in sec['Rules'].strip().splitlines():
        a, rest = line.split(',')
        cons, w = rest.split('(')
        rules.append(([int(v) for v in a.split()], [int(v) for v in cons.split()], float(w.split(')')[0])))
    return ins, outs, rules

def evalfis(x, fis, npts=101):
    """Mamdani: AND=min, implication=min, aggregation=max, centroid over 101 points (MATLAB defaults in the files)."""
    ins, outs, rules = fis
    res = []
    for o, (rng, mfs) in enumerate(outs):
        xs = np.linspace(rng[0], rng[1], npts)
        agg = np.zeros(npts)
        for ante, cons, w in rules:
            mu = []
            for k, idx in enumerate(ante):
                if idx == 0: continue
                v = trimf(x[k], *ins[k][1][abs(idx) - 1])
                mu.append(1 - v if idx < 0 else v)
            fire = min(mu) * w
            if cons[o] == 0: continue
            agg = np.maximum(agg, np.minimum(fire, trimf(xs, *mfs[cons[o] - 1])))
        res.append((xs * agg).sum() / agg.sum() if agg.sum() > 0 else (rng[0] + rng[1]) / 2)
    return np.array(res)

def two_link(Re, Ze, sign):
    """Their symbolic closed form; constants are for links 360 and 228 (17424=132^2, 345744=588^2, 77616=360^2-228^2)."""
    Re, Ze = complex(Re), complex(Ze)
    rt = np.sqrt(-(Re**2 + Ze**2 - 17424) * (Re**2 + Ze**2 - 345744))
    S = 456 * Ze + sign * rt
    D = Re**2 + 456 * Re + Ze**2 - 77616
    d1 = -2 * np.arctan((Re**2 * S / D - 77616 * S / D - 1176 * Ze + Ze**2 * S / D + 456 * Re * S / D) / (Re**2 + 720 * Re + Ze**2 + 77616))
    d2 = 2 * np.arctan(S / D)
    return (d1*180/np.pi).real, (d2*180/np.pi).real, abs(rt.imag) > 0  # MATLAB real(radtodeg(.)) ; flag: target out of reach

def ok(d1, d2, d4):
    return d2 <= d1 + 118 and d2 >= d1 - 120 and -29 < d1 < 120 and d4 <= d2 + 78 and d4 >= d2 - 78

L = (360.4, 228.5, 165.4)
def fk(d1, d2, d4): return (L[0]*np.cos(np.radians(d1)) + L[1]*np.cos(np.radians(d2)) + L[2]*np.cos(np.radians(d4)),
                            L[0]*np.sin(np.radians(d1)) + L[1]*np.sin(np.radians(d2)) + L[2]*np.sin(np.radians(d4)))

def go_cart_robot(fis, R, Z, DEG):
    """Returns (Rerr, Zerr, angles, how) exactly as the MATLAB control flow would."""
    r = R; i = 3
    if DEG == 1:
        deg4 = float(evalfis([r, Z], fis)[0]); deg4b = deg4; i = 1
    else:
        deg4 = -90.0; deg4b = deg4
    unreach = []
    Re, Ze = r - 165.4*np.cos(np.radians(deg4)), Z - 165.4*np.sin(np.radians(deg4))
    a1, a2, u = two_link(Re, Ze, +1); b1, b2, _ = two_link(Re, Ze, -1)
    if ok(a1, a2, deg4):
        x, z = fk(a1, a2, deg4); return R - (x + 3), Z - (z + 384), (a1, a2, deg4), 'first branch (+384/+3 bug)', u
    if ok(b1, b2, deg4):
        x, z = fk(b1, b2, deg4); return R - (x + 3), Z - (z + 384), (b1, b2, deg4), 'first branch (+384/+3 bug)', u
    s1 = s2 = s1b = s2b = (np.nan, np.nan, False)
    while deg4 < 250 or deg4b > -250:
        if i > 1: deg4 += 1; deg4b -= 1
        if deg4 <= 250:
            Re, Ze = r - 165.4*np.cos(np.radians(deg4)), Z - 165.4*np.sin(np.radians(deg4))
            s1, s2 = two_link(Re, Ze, +1), two_link(Re, Ze, -1)
        if deg4b >= -250:
            Re, Ze = r - 165.4*np.cos(np.radians(deg4b)), Z - 165.4*np.sin(np.radians(deg4b))
            s1b, s2b = two_link(Re, Ze, +1), two_link(Re, Ze, -1)
        for (d1, d2, un), d4 in ((s1b, deg4b), (s2b, deg4b), (s1, deg4), (s2, deg4)):
            if ok(d1, d2, d4):
                x, z = fk(d1, d2, d4); return R - x, Z - z, (d1, d2, d4), 'loop', un
        i += 1
    return np.nan, np.nan, None, 'no solution', True

if __name__ == '__main__':
    m = sio.loadmat('oiks/simulation/workspace_Exce_3Apr.mat', squeeze_me=True)
    ZR = m['ZR']
    fis = readfis('oiks/simulation/MyFis3.fis')
    out = {}
    for DEG, nm in ((0, 'Analytic'), (1, 'Hybrid Analytic')):
        rows = [go_cart_robot(fis, x, y, DEG) for x, y in ZR]
        e = np.array([np.hypot(a, b) for a, b, *_ in rows])
        how = [h for *_, h, _ in rows]; un = np.array([u for *_, u in rows])
        print(f'{nm}: true position error mm  mean {np.nanmean(e):.3f}  std {np.nanstd(e, ddof=1):.3f}  median {np.nanmedian(e):.3f}  max {np.nanmax(e):.1f}')
        print('   paths:', {h: how.count(h) for h in set(how)}, '  solution taken from an out-of-reach (complex) sqrt:', int(un.sum()))
        print('   error percentiles 50/90/99 mm:', np.nanpercentile(e, [50, 90, 99]).round(3), '  n > 1 mm:', int((e > 1).sum()), ' n > 100 mm:', int((e > 100).sum()))
        out[nm] = (e, rows)
    # FIS sanity: initial theta3 estimates
    th = np.array([evalfis([x, y], fis)[0] for x, y in ZR]); print('MyFis3 theta3 estimate range', th.min().round(1), th.max().round(1))
    np.save('oiks_analytic_err.npy', np.vstack([out['Analytic'][0], out['Hybrid Analytic'][0]]))
