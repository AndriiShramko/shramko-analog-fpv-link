/* SPDX-License-Identifier: AGPL-3.0-or-later */
/* Host test for the vendored sdr_command_reader.h (OpenN3Display, pin 2fa8927).
 *
 * sdr_command_reader.h is the daemon's append-only command-journal reader. It
 * uses the daemon's sys_lseek / sys_read wrappers and the s64 type; this host
 * test provides those (wrapping the real _lseek / _read) so the vendored header
 * compiles unchanged, and pins the contract the journal relies on: only complete
 * lines are returned, a partial append is preserved for the next poll, an
 * oversized record is discarded through its newline (never executed as a
 * fragment), and a truncated journal restarts the command stream.
 * sdr_cmd_has_digital is a pure scan for the "set-mode digital" command.
 *
 * The journal file is opened _O_BINARY: on the daemon's target the file I/O has
 * no text/binary distinction, and the Windows host must not translate the
 * command newlines either, or the byte offsets the reader tracks would drift.
 *
 * Build (zig cc, from the repo root):
 *   python -m ziglang cc -O2 -I demod/dsp/sdr_command_reader -o build_test_sdr_command_reader.exe demod/dsp/sdr_command_reader/test_sdr_command_reader.c
 */
#include <stdint.h>
#include <stddef.h>
#include <stdio.h>
#include <string.h>
#include <fcntl.h>
#ifdef _WIN32
#include <io.h>
#else
/* Linux and Mac have the same functions without the underscore, and no text mode to switch off. */
#include <unistd.h>
#define _open open
#define _close close
#define _read read
#define _write write
#define _lseek lseek
#define _chsize ftruncate
#define _O_RDWR O_RDWR
#define _O_CREAT O_CREAT
#define _O_TRUNC O_TRUNC
#define _O_BINARY 0
#endif

/* The daemon's wrappers and types, provided here so the vendored header
 * compiles unchanged on the host. */
typedef int64_t s64;
static s64 sys_lseek(int fd, s64 offset, int whence) { return (s64)_lseek(fd, (long)offset, whence); }
static s64 sys_read(int fd, void *buf, size_t count) { return (s64)_read(fd, buf, (unsigned int)count); }

#include "sdr_command_reader.h"

static int fails;
#define CHECK(c, ...) do { if (!(c)) { fails++; printf("FAIL %s:%d: ", __FILE__, __LINE__); printf(__VA_ARGS__); printf("\n"); } } while (0)

/* sdr_cmd_has_digital is a pure scan for the "set-mode digital" command. */
static void test_has_digital(void)
{
    CHECK(sdr_cmd_has_digital("set-mode digital\n") == 1, "set-mode digital detected");
    CHECK(sdr_cmd_has_digital("set-mode analog\nset-mode digital\n") == 1, "digital on the second line");
    CHECK(sdr_cmd_has_digital("set-mode digital") == 1, "digital without a trailing newline");
    CHECK(sdr_cmd_has_digital("set-mode analog\n") == 0, "analog only");
    CHECK(sdr_cmd_has_digital("set-mode digitalx\n") == 0, "digitalx is not digital");
    CHECK(sdr_cmd_has_digital("") == 0, "empty");
}

/* The journal reader on a real temp file: complete lines, partial preservation. */
static void test_reader(void)
{
    const char *path = "build_test_cmd_journal.tmp";
    int fd = _open(path, _O_RDWR | _O_BINARY | _O_CREAT | _O_TRUNC, 0644);
    if (fd < 0) { CHECK(0, "temp file open failed"); return; }

    sdr_cmd_cursor cur;
    char buf[64];

    /* Tail the empty journal: the cursor sits at the (empty) end. */
    sdr_cmd_tail(fd, &cur);
    CHECK(cur.offset == 0, "tail of an empty journal is 0");
    CHECK(cur.discard_line == 0, "tail clears discard_line");

    /* Append a complete command; the reader returns it (newline included). */
    const char *cmd1 = "set-mode digital\n";
    _write(fd, cmd1, (unsigned)strlen(cmd1));
    s64 n = sdr_cmd_read(fd, &cur, buf, sizeof buf);
    CHECK(n == (s64)strlen(cmd1), "a complete line is returned with its newline");
    CHECK(strcmp(buf, cmd1) == 0, "the complete line content");

    /* Append a partial line (no newline yet); nothing is returned and it is kept. */
    const char *part = "set-ga";
    _write(fd, part, (unsigned)strlen(part));
    n = sdr_cmd_read(fd, &cur, buf, sizeof buf);
    CHECK(n == 0, "a partial line returns nothing");

    /* Complete the partial line; the reader now returns the full line. */
    const char *rest = "in 5\n";
    _write(fd, rest, (unsigned)strlen(rest));
    n = sdr_cmd_read(fd, &cur, buf, sizeof buf);
    CHECK(n == (s64)strlen("set-gain 5\n"), "the completed line is returned");
    CHECK(strcmp(buf, "set-gain 5\n") == 0, "the completed line content");

    _close(fd);
    remove(path);
}

/* An oversized record is discarded through its newline, never run as a fragment. */
static void test_oversized(void)
{
    const char *path = "build_test_cmd_oversized.tmp";
    int fd = _open(path, _O_RDWR | _O_BINARY | _O_CREAT | _O_TRUNC, 0644);
    if (fd < 0) { CHECK(0, "temp file open failed"); return; }

    sdr_cmd_cursor cur;
    char buf[64]; /* cap-1 == 63, so a 100-char record is oversized */

    sdr_cmd_tail(fd, &cur);

    /* 100 'x' followed by a newline: longer than the buffer. */
    char big[101];
    memset(big, 'x', 100);
    big[100] = '\n';
    _write(fd, big, sizeof big);

    /* The reader discards the record across polls and returns nothing. */
    s64 n1 = sdr_cmd_read(fd, &cur, buf, sizeof buf);
    s64 n2 = sdr_cmd_read(fd, &cur, buf, sizeof buf);
    CHECK(n1 == 0 && n2 == 0, "the oversized record is discarded, nothing returned");
    CHECK(buf[0] == 0, "the oversized record leaves the buffer empty");

    /* After the discard, a normal command is read again. */
    const char *cmd = "set-mode digital\n";
    _write(fd, cmd, (unsigned)strlen(cmd));
    s64 n = sdr_cmd_read(fd, &cur, buf, sizeof buf);
    CHECK(n == (s64)strlen(cmd) && strcmp(buf, cmd) == 0, "a normal command after the discard");

    _close(fd);
    remove(path);
}

/* A truncated journal (the file shrank below the cursor) restarts the stream. */
static void test_truncate(void)
{
    const char *path = "build_test_cmd_truncate.tmp";
    int fd = _open(path, _O_RDWR | _O_BINARY | _O_CREAT | _O_TRUNC, 0644);
    if (fd < 0) { CHECK(0, "temp file open failed"); return; }

    sdr_cmd_cursor cur;
    char buf[64];

    const char *cmd1 = "set-mode digital\n";
    const char *cmd2 = "set-gain 5\n";
    _write(fd, cmd1, (unsigned)strlen(cmd1));
    _write(fd, cmd2, (unsigned)strlen(cmd2));

    /* Read both commands from the start as one chunk. */
    cur.offset = 0;
    cur.discard_line = 0;
    s64 n = sdr_cmd_read(fd, &cur, buf, sizeof buf);
    CHECK(n == (s64)(strlen(cmd1) + strlen(cmd2)), "both commands returned as one chunk");
    CHECK(strcmp(buf, "set-mode digital\nset-gain 5\n") == 0, "the chunk content");

    /* Truncate the journal back to just the first command. */
    _chsize(fd, (long)strlen(cmd1));

    /* The cursor (now past the new end) resets and the stream restarts from 0. */
    n = sdr_cmd_read(fd, &cur, buf, sizeof buf);
    CHECK(n == (s64)strlen(cmd1), "after truncation the stream restarts");
    CHECK(strcmp(buf, cmd1) == 0, "after truncation the first command is re-read");

    _close(fd);
    remove(path);
}

int main(void)
{
    test_has_digital();
    test_reader();
    test_oversized();
    test_truncate();
    printf(fails ? "sdr_command_reader: %d FAILED\n" : "sdr_command_reader: ALL PASS\n", fails);
    return fails != 0;
}