/*
 * Reconstitute one exact Ready executable, streaming forward only.
 * fd 3: immutable reference bytes. stdin: decoded change stream. stdout: target.
 * No paths, subprocesses, seeks, writes to the reference, or shared libraries.
 * Integrity and the target SHA-256 are independently checked by the controller.
 */
#include <errno.h>
#include <stdint.h>
#include <unistd.h>

static int transfer(int fd, uint8_t *p, size_t n) {
    while (n) {
        ssize_t got = fd == 1 ? write(fd, p, n) : read(fd, p, n);
        if (got < 0 && errno == EINTR) continue;
        if (got <= 0) return 0;
        p += got;
        n -= (size_t)got;
    }
    return 1;
}

static int at_end(int fd) {
    uint8_t ch;
    ssize_t n;
    do { n = read(fd, &ch, 1); } while (n < 0 && errno == EINTR);
    return n == 0;
}

static uint32_t u32(const uint8_t *p) {
    return p[0] | ((uint32_t)p[1] << 8) | ((uint32_t)p[2] << 16) | ((uint32_t)p[3] << 24);
}

enum operation { SKIP, LITERAL, ADD };
static int copy(enum operation op, uint32_t count) {
    static uint8_t block[8192], old[8192];
    while (count) {
        size_t n = count < sizeof block ? count : sizeof block;
        if (op != LITERAL && !transfer(3, old, n)) return 0;
        if (op != SKIP) {
            if (!transfer(0, block, n)) return 0;
            if (op == ADD) {
                for (size_t i = 0; i < n; ++i) block[i] += old[i];
            }
            if (!transfer(1, block, n)) return 0;
        }
        count -= (uint32_t)n;
    }
    return 1;
}

int main(void) {
    uint8_t h[12];
    if (!transfer(0, h, sizeof h) || h[0]!='J' || h[1]!='F' || h[2]!='I' || h[3]!='1') return 2;
    uint32_t src = u32(h+4), dst = u32(h+8);
    if (!src || !dst) return 2;
    while (src || dst) {
        if (!transfer(0, h, sizeof h)) return 3;
        uint32_t skip = u32(h), literal = u32(h+4), add = u32(h+8);
        if (!(skip || literal || add) || skip > src || literal > dst ||
            add > src - skip || add > dst - literal) return 3;
        if (!copy(SKIP, skip) || !copy(LITERAL, literal) || !copy(ADD, add)) return 4;
        src -= skip + add;
        dst -= literal + add;
    }
    return at_end(3) && at_end(0) ? 0 : 5;
}
