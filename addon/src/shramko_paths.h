// SPDX-License-Identifier: AGPL-3.0-or-later
/* shramko_paths.h: at the end of the SDK's tg_contract.h, for the standalone build. Everything analog_view may read or
 * write lives in one folder under /data/local/tmp, which the launcher creates and removes; nothing under /vendor,
 * /system or /data/tinkerglass. From release v0.4, unchanged. */
#include "shramko_config.h"
#ifdef SHRAMKO_STANDALONE
#undef TG_PATH_DATA_ROOT
#undef TG_PATH_CONFIG
#undef TG_PATH_DATA
#undef TG_PATH_STATE
#undef TG_PATH_LOG
#undef TG_PATH_RUN
#undef TG_PATH_ANALOG_DIR
#define TG_PATH_DATA_ROOT "/data/local/tmp/shramko-v04"
#define TG_PATH_CONFIG "/data/local/tmp/shramko-v04/config"
#define TG_PATH_DATA "/data/local/tmp/shramko-v04/data"
#define TG_PATH_STATE "/data/local/tmp/shramko-v04/state"
#define TG_PATH_LOG "/data/local/tmp/shramko-v04/log"
#define TG_PATH_RUN "/data/local/tmp/shramko-v04/run"
#define TG_PATH_ANALOG_DIR "/data/local/tmp/shramko-v04/data/analog"
#endif
