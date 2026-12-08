"""Daemon patch v4: AUTO antenna in the snapshot decoder = both antennas (mask 0x0c),
combined after detection (cvbs_snap MRC), per-line gate stats in status/HUD."""
p = 'C:/dev/ggl-analog-fix/s2_sdr_daemon.c'
s = open(p, encoding='utf-8').read()

def rep(old, new, count=1):
    global s
    n = s.count(old)
    assert n == count, (old[:60], n)
    s = s.replace(old, new)

# 1. globals
rep('static u32             g_snap_decode_ms = 0u;\n',
    'static u32             g_snap_decode_ms = 0u;\n'
    'static int             g_snap_mrc = 0;          /* last snapshot used both antennas */\n'
    '/* Both analog antennas in one capture: [Ia,Qa,Ib,Qb] per step, same bytes per\n'
    ' * step (and so the same time span) as a single antenna [I,Q,0,0]. */\n'
    '#define ODJI_SNAP_MRC_MASK 0x0000000cu\n')

# 2. snap_process takes the mrc flag
rep('static void snap_process(const u8 *buf, u32 nbytes, int pair, int force_chain, int combine,\n'
    '                         u32 *out_hsync, int *out_cvbs_ok)\n',
    'static void snap_process(const u8 *buf, u32 nbytes, int pair, int force_chain, int combine,\n'
    '                         int mrc, u32 *out_hsync, int *out_cvbs_ok)\n')
rep('    if (steps >= 20000u && pair) {\n        if (combine) {',
    '    if (steps >= 20000u && pair && mrc) {\n'
    '        lane = CVBS_SNAP_LANE_MRC;\n'
    '    } else if (steps >= 20000u && pair) {\n        if (combine) {')
rep('    int lines = 0;\n    if (steps >= 20000u) {',
    '    g_snap_mrc = (lane == CVBS_SNAP_LANE_MRC);\n    int lines = 0;\n    if (steps >= 20000u) {')

# 3. main loop: AUTO / COMBINE -> capture both antennas and combine after detection
rep('                int comb  = (g_ant_mode == ODJI_ANT_COMBINE) ? 1 : 0;\n'
    '                if (g_use_snap && g_snap_need_bw) {',
    '                int comb  = (g_ant_mode == ODJI_ANT_COMBINE) ? 1 : 0;\n'
    '                int mrc   = g_use_snap && (g_ant_mode == ODJI_ANT_AUTO || g_ant_mode == ODJI_ANT_COMBINE);\n'
    '                u32 cap_mask = mrc ? ODJI_SNAP_MRC_MASK : g_ant_mask;\n'
    '                if (mrc) { pair = 1; force = 0; comb = 0; }\n'
    '                if (g_use_snap && g_snap_need_bw) {')
rep('                if (s2_cmd(fd, CMD_IQ_CAPTURE, 0x00103100u, ANALOG_IQ_BYTES, g_ant_mask, 0xffffu,\n'
    '                           &rsp, g_iq_buf, sizeof(g_iq_buf), 3000) == 0) {\n'
    '                    unroll_iq_buf(rsp.len, rsp.status);',
    '                if (s2_cmd(fd, CMD_IQ_CAPTURE, 0x00103100u, ANALOG_IQ_BYTES, cap_mask, 0xffffu,\n'
    '                           &rsp, g_iq_buf, sizeof(g_iq_buf), 3000) == 0) {\n'
    '                    unroll_iq_buf(rsp.len, rsp.status);')
rep('snap_process(g_iq_buf, rsp.len, pair, force, comb, &hsync, &cvbs_ok);',
    'snap_process(g_iq_buf, rsp.len, pair, force, comb, mrc, &hsync, &cvbs_ok);')

# 4. no periodic antenna re-probe while both antennas are combined (it stalls the picture)
rep('            if (g_ant_mode == ODJI_ANT_AUTO && (++auto_tick % 90u) == 0u) {',
    '            if (g_ant_mode == ODJI_ANT_AUTO && !(g_use_snap && g_route == ODJI_ROUTE_HOST_I16) &&\n'
    '                (++auto_tick % 90u) == 0u) {')

# 5. status + HUD
rep('    char buf[768], *p = buf;\n    s32 tc = read_soc_temp_c();',
    '    char buf[1024], *p = buf;\n    s32 tc = read_soc_temp_c();')
rep('        p = buf_str(p, "snap_lines=");   p = buf_u64(p, g_snap.lines_written);   p = buf_str(p, "\\n");\n',
    '        p = buf_str(p, "snap_lines=");   p = buf_u64(p, g_snap.lines_written);   p = buf_str(p, "\\n");\n'
    '        p = buf_str(p, "snap_rejected="); p = buf_u64(p, g_snap.lines_rejected); p = buf_str(p, "\\n");\n'
    '        p = buf_str(p, "snap_ant=");     p = buf_str(p, g_snap_mrc ? "mrc" : "single"); p = buf_str(p, "\\n");\n')
rep('        p = buf_str(p, g_snap.is_pal ? "PAL " : "NTSC ");\n        p = buf_str(p, "L"); p = buf_u64(p, g_snap.lines_written);',
    '        p = buf_str(p, g_snap.is_pal ? "PAL " : "NTSC ");\n'
    '        if (g_snap_mrc) p = buf_str(p, "2ANT ");\n'
    '        p = buf_str(p, "L"); p = buf_u64(p, g_snap.lines_written);')

open(p, 'w', encoding='utf-8', newline='\n').write(s)
print('patched')
