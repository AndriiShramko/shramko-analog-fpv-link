// SPDX-License-Identifier: AGPL-3.0-or-later
/* Host harness for demod/dsp/settings — an adaptation of tinkglass mods/analog/test/settings_test.c.
 * settings.c on its own: the key=value file's keys and their defaults, and what settings_apply
 * hands to the demodulator's switches. The original also exercises settings against picture.c's
 * field_calm and fm_cvbs_demod's despike_q13; those live in their own ports (#203, #194) and are
 * covered by their own harnesses, so the cross-module checks are left to them. */
/* Unlike tinkglass's test (which includes settings.c), this one links against settings.c as a separate object. */
#include "settings.h"
#include <stdio.h>
#include <stdlib.h>
#include <string.h>

/* fm_cvbs_demod.h's click-filter values (PR #194), as the settings file spells them */
#define CVBS_CLICK_OFF      0
#define CVBS_CLICK_SPIKES   1
#define CVBS_CLICK_IMPULSES 2

static int fails;
#define CHECK(c) do { if (!(c)) { fails++; printf("FAIL %s:%d: %s\n", __FILE__, __LINE__, #c); } } while (0)

static analog_settings_t from(const char *text) {
    const char *path = "test_settings_tmp.conf";
    FILE *f = fopen(path, "w");
    if (!f) abort();
    fputs(text, f);
    fclose(f);
    analog_settings_t s;
    settings_read(path, &s);
    remove(path);
    return s;
}

int main(void) {
    analog_settings_t s;
    settings_read("/nonexistent/analog.conf", &s);
    CHECK(s.wide == 1 && s.combine == 2 && s.click_filter == CVBS_CLICK_IMPULSES && s.temporal == 1 && s.shape == PIC_SHAPE_43);
    CHECK(s.channel_filter == 1 && s.steady_black == 1 && s.flywheel == 1 && s.hold_lost == 1);
    CHECK(s.hud_side == 3 && s.hud_vpos == 2 && s.hud_size == 1);
    CHECK(s.cp_offload == 1);
    s = from("cp_offload=0\n");
    CHECK(s.cp_offload == 0);
    s = from("record_fields=1\nbandwidth=20 MHz\nclick_filter=Off\ntemporal_filter=0\n");
    CHECK(s.wide == 1 && s.click_filter == 0 && s.temporal == 0 && s.combine == 2);
    CHECK(s.shape == PIC_SHAPE_43);
    s = from("picture_shape=16:9\n");
    CHECK(s.shape == PIC_SHAPE_169);
    s = from("picture_shape=Native 2x\n");
    CHECK(s.shape == PIC_SHAPE_2X);
    s = from("picture_shape=4:3\n");
    CHECK(s.shape == PIC_SHAPE_43);
    s = from("picture_shape=2:1\n");
    CHECK(s.shape == PIC_SHAPE_43);
    s = from("bandwidth=20 MHz\nantennas=Two combined\n");
    CHECK(s.wide == 1 && s.combine == 1);
    s = from("antennas=All four\n");
    CHECK(s.combine == 2);
    s = from("antennas=Best one\n");
    CHECK(s.combine == 0);
    s = from("bandwidth=10 MHz\nclick_filter=Single samples\n");
    CHECK(s.wide == 0 && s.click_filter == 1 && s.temporal == 1);
    s = from("bandwidth=\nantennas=x\nclick_filter=x\n");
    CHECK(s.wide == 1 && s.combine == 2 && s.click_filter == CVBS_CLICK_IMPULSES);

    /* the old 0/1 are not among click_filter's choices: the default, as Settings shows it */
    s = from("click_filter=0\n");
    CHECK(s.click_filter == CVBS_CLICK_IMPULSES);
    s = from("click_filter=1\n");
    CHECK(s.click_filter == CVBS_CLICK_IMPULSES);

    /* click_filter's third choice and the switches (on unless set off) */
    CHECK(s.channel_filter == 1 && s.steady_black == 1);
    s = from("channel_filter=0\nsteady_black=0\nsync_flywheel=0\nhold_lost_lines=0\n");
    CHECK(s.channel_filter == 0 && s.steady_black == 0 && s.flywheel == 0 && s.hold_lost == 0);
    s = from("click_filter=Phase impulses\nchannel_filter=1\nsteady_black=1\n");
    CHECK(s.click_filter == CVBS_CLICK_IMPULSES && s.channel_filter == 1 && s.steady_black == 1);
    s = from("click_filter=Off\n");
    CHECK(s.click_filter == CVBS_CLICK_OFF);
    s = from("click_filter=Single samples\n");
    CHECK(s.click_filter == CVBS_CLICK_SPIKES);
    {
        int despike = 0, steady = 0, calm = 1, lowpass = 0, fly = 0, hold = 0;
        s = from("click_filter=Phase impulses\nchannel_filter=1\nsteady_black=1\n");
        settings_apply(&s, &despike, &steady, &calm, &lowpass, &fly, &hold);
        CHECK(despike == CVBS_CLICK_IMPULSES && steady == 1 && lowpass == 1 && fly == 1 && hold == 1);
        s = from("sync_flywheel=0\nhold_lost_lines=0\n");
        settings_apply(&s, &despike, &steady, &calm, &lowpass, &fly, &hold);
        CHECK(fly == 0 && hold == 0);
    }

    s = from("hud_side=Center\nhud_vpos=Middle\n");
    CHECK(s.hud_side == 3 && s.hud_vpos == 1);
    s = from("hud_side=Left\nhud_vpos=Top\n");
    CHECK(s.hud_side == 1 && s.hud_vpos == 2);

    if (fails) return 1;
    puts("settings: ok");
    return 0;
}