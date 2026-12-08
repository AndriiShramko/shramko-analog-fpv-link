# SPDX-License-Identifier: AGPL-3.0-or-later
"""Skeptic Monte-Carlo of the CURRENT snapshot chain, LED event -> photon at mid screen.
Assumptions (each marked; ms):
  camera: point read once per NTSC field (16.683), pixel latency c0=1.5, exposure/2=0.5 (estimate)
  CMD_IQ_CAPTURE arms the DMA when the request arrives (s2_ap_hook.c:683-693), fills
    ANALOG_IQ_BYTES=1,966,080 B at 122.88 MB/s = 16.0 ms (s2_sdr_daemon.c:514), freeze polled with
    VTASK_DELAY(1) (s2_ap_hook.c:709-729) -> +0..1 ms; the foreign producer owns ring bytes
    [0x28000,0xA0000) = 1.33..5.33 ms of the fill, so the valid run is 5.33..16.0 ms (10.67 ms).
  USB payload after freeze: USB_MS (measured total ~90 ms incl. the 16 ms fill -> ~73 ms)
  process_iq_frame: PROC (unmeasured, s2_sdr_daemon.c:1686), snap decode 17-21 (measured), write 2
  loop period = sum of the above (requests back to back, s2_sdr_daemon.c:1682-1692)
  mod_sdr_view: free-running poll, usleep(50000) + read 921,664 B + blit (WORK) per cycle
    (sv_worker_main 0x2650-0x275c); picture taken at the first poll after the rename
  compositor: COMP_FRAMES whole 100.08 Hz frames after the repush, latch 1 ms before vsync,
    then scan to mid row (4.85 ms)
"""
import numpy as np

rng = np.random.default_rng(11)
FIELD = 1000 / 59.94
VS = 1000 / 100.08
N = 20000


def sim(USB_MS=73.0, PROC=5.0, WORK=6.0, COMP_FRAMES=0, p_note=""):
    out = []
    # timeline of snapshot requests
    T = 600000.0
    r = [0.0]
    while r[-1] < T:
        fill_end = 16.0 + rng.uniform(0, 1)
        dec = rng.uniform(17, 21)
        r.append(r[-1] + fill_end + USB_MS + PROC + dec + 2.0)
    r = np.array(r)
    mod_phase = rng.uniform(0, 50 + WORK)
    vs_phase = rng.uniform(0, VS)
    cam_phase = rng.uniform(0, FIELD)            # readout instant of the mid-screen point
    ev = rng.uniform(1000, T - 2000, N)
    for e in ev:
        t_need = e + 0.5                          # exposure/2
        k0 = np.searchsorted(r, t_need - 16.0)
        found = None
        for k in range(max(0, k0 - 1), k0 + 8):
            w0, w1 = r[k] + 5.33, r[k] + 16.0
            # readouts in [max(w0, t_need), w1]
            lo = max(w0, t_need)
            m = np.ceil((lo - cam_phase) / FIELD)
            tr = cam_phase + m * FIELD
            if tr <= w1:
                found = k
                break
        if found is None:
            continue
        k = found
        t_pub = r[k] + 16.5 + USB_MS + PROC + 19.0 + 2.0
        per = 50 + WORK
        m = np.ceil((t_pub - mod_phase) / per)
        t_mod = mod_phase + m * per + WORK
        m = np.ceil((t_mod + 1.0 - vs_phase) / VS) + COMP_FRAMES
        t_ph = vs_phase + m * VS + 4.85 + 1.5      # + camera pixel latency c0
        out.append(t_ph - e)
    a = np.array(out)
    print("USB %4.0f PROC %3.0f WORK %2.0f COMP+%d: n=%d min %6.1f mean %6.1f p95 %6.1f max %6.1f  (loop %.0f ms)" % (
        USB_MS, PROC, WORK, COMP_FRAMES, len(a), a.min(), a.mean(), np.percentile(a, 95), a.max(),
        np.mean(np.diff(r))))


if __name__ == "__main__":
    sim()
    sim(PROC=15.0)
    sim(COMP_FRAMES=1)
    sim(PROC=15.0, WORK=10.0, COMP_FRAMES=2)
