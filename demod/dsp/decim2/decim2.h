/* SPDX-License-Identifier: AGPL-3.0-or-later
 * decim2.h -- 2x decimation candidates for the radio core (issue #18).
 *
 * In one stock-radio state the receive ring runs at 30.72 MS/s; the 1 ms records and the decoder chain expect
 * 15.36 MS/s, so the radio core (Cortex-M7, caches off) has to halve the rate before or inside the FM
 * discriminator. Its budget is tight: the record kernel costs about 32 cycles per output sample against a budget
 * of about 41. This module is the comparison set, freestanding C99: no libc, no malloc, integer only. It links
 * into the M7 hook and the host tests alike.
 *
 * Input is interleaved int16 I/Q at the 2x rate: the buffer holds 2*n_in int16 (I,Q,I,Q,...), n_in complex
 * samples, the RXDFE 12-bit range (|x| <= 2048; do not feed full-scale 16-bit without a pre-shift, same rule as
 * docs/latency/prior-art/kernel/fm_mrc_lut.h). Output is 1x rate: 2*m int16, m = n_in/2 complex samples, or
 * m-1 int8 phase steps for decim2_disc2 (the last input sample has no pair; the caller carries it over to the
 * next chunk, like fmk_state_t in the prior-art header). Functions are out-of-place.
 *
 * The candidates:
 *   decim2_pick1     take one sample of two (free);
 *   decim2_avg2      average of two samples (cheap, a crude low-pass);
 *   decim2_halfband  half-band FIR, Q15, 7/11/15 taps, every second tap zero (SMLAD-friendly);
 *   decim2_disc2     the discriminator across two samples: arg(z[2k+2] * conj(z[2k])), the sum of two phase
 *                    steps, quantised to int8 (codes_per_pi codes == pi), out straight to the stream format.
 */
#ifndef DECIM2_H
#define DECIM2_H

#include <stdint.h>

int decim2_pick1(const int16_t *in, int n_in, int16_t *out);
int decim2_avg2(const int16_t *in, int n_in, int16_t *out);

/* ntaps must be 7, 11 or 15; decim2_halfband_coeffs returns the Q15 taps or 0 for anything else. */
const int16_t *decim2_halfband_coeffs(int ntaps);
int decim2_halfband(const int16_t *in, int n_in, int ntaps, int16_t *out);

/* codes_per_pi is 127 today (PH_CODES_PER_PI in demod/stream/stream_ph.h). */
int decim2_disc2(const int16_t *in, int n_in, int8_t *out, int codes_per_pi);

#endif /* DECIM2_H */