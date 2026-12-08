"""Switch s2_sdr_daemon.c snapshots from plain MRC to DIV (MRC, or the better antenna alone) and report it."""
p = 'C:/dev/ggl-analog-fix/s2_sdr_daemon.c'
s = open(p, encoding='utf-8').read()

o = '''        lane = CVBS_SNAP_LANE_MRC;
    } else if (steps >= 20000u && pair) {'''
n = '''        lane = CVBS_SNAP_LANE_DIV;   /* MRC, or the better antenna alone when the other is far worse */
    } else if (steps >= 20000u && pair) {'''
assert o in s, 'lane'
s = s.replace(o, n)

o = '    g_snap_mrc = (lane == CVBS_SNAP_LANE_MRC);'
assert o in s, 'flag'
s = s.replace(o, '    g_snap_mrc = (lane == CVBS_SNAP_LANE_DIV);')

o = '        if (g_snap_mrc) p = buf_str(p, "2ANT ");'
n = '        if (g_snap_mrc) p = buf_str(p, g_snap.lane_a_weight_pm == 500u ? "2ANT " : (g_snap.lane_a_weight_pm ? "ANT-A " : "ANT-B "));'
assert o in s, 'hud'
s = s.replace(o, n)

o = '        p = buf_str(p, "snap_ant=");     p = buf_str(p, g_snap_mrc ? "mrc" : "single"); p = buf_str(p, "\\n");'
n = ('        p = buf_str(p, "snap_ant=");     p = buf_str(p, !g_snap_mrc ? "single" : (g_snap.lane_a_weight_pm == 500u ? "mrc" : '
     '(g_snap.lane_a_weight_pm ? "div-a" : "div-b"))); p = buf_str(p, "\\n");\n'
     '        p = buf_str(p, "snap_lane_q_x1e4="); p = buf_u64(p, (u64)(g_snap.lane_q_a * 10000.0f)); p = buf_str(p, ",");\n'
     '        p = buf_u64(p, (u64)(g_snap.lane_q_b * 10000.0f)); p = buf_str(p, "\\n");\n'
     '        p = buf_str(p, "snap_ln_frac_x1000="); p = buf_s64(p, (s64)g_snap.ln_frac_x1000); p = buf_str(p, "\\n");')
assert o in s, 'status'
s = s.replace(o, n)
open(p, 'w', encoding='utf-8').write(s)
print('patched')
