/*
 * uinput_touch —— 用 shell uid 创建一个虚拟触摸屏，并从 stdin 读命令注入触摸。
 *
 * 这是「路线 C 的手」：眼睛（MediaProjection）在 App 里，手在这里。
 * 用 shell 域跑（adb shell 或 Shizuku 的 newProcess），因为 /dev/uinput
 * 只有 shell/root 打得开，普通应用 uid 不行。
 *
 * 协议（一行一条，不区分大小写）：
 *     d <slot> <x> <y>   按下
 *     m <slot> <x> <y>   移动
 *     u <slot>           抬起
 *     q                  退出
 *   每条命令自己带 SYN_REPORT，所以调用方不需要再发同步。
 *
 * 一次性执行：
 *     uinput_touch -p 1080 2400 -c "d 0 500 1200;u 0"
 *   适合「一次调用做一次手势」的场合（进程启动约 20–40ms）。
 *
 * 坐标：
 *   默认按设备的绝对量程 0..32767 解释。
 *   加 -p <宽> <高> 后按像素解释，内部自动换算（如 -p 1080 2400）。
 *
 * 编译（NDK）：
 *     $CC -O2 -o uinput_touch uinput_touch.c
 *   Linux 上做语法/逻辑验证：
 *     gcc -O2 -Wall -Wextra -o uinput_touch native/uinput_touch.c
 *
 * 注意：这会在系统里多出一个 SOURCE_TOUCHSCREEN 设备。系统层面能枚举到两块
 * 触摸屏，这是可观测的异常——用它之前先想清楚这一点。
 */

#include <errno.h>
#include <fcntl.h>
#include <linux/input.h>
#include <linux/uinput.h>
#include <stdint.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <sys/ioctl.h>
#include <unistd.h>

#define DEV_PATH "/dev/uinput"
#define COORD_MAX 32767

static int fd = -1;
static int px_w = 0, px_h = 0; /* 非 0 表示按像素坐标解释 */

static void die(const char *msg) {
    fprintf(stderr, "uinput_touch: %s: %s\n", msg, strerror(errno));
    if (fd >= 0) {
        ioctl(fd, UI_DEV_DESTROY);
        close(fd);
    }
    exit(1);
}

static void emit(uint16_t type, uint16_t code, int32_t value) {
    struct input_event ev;
    memset(&ev, 0, sizeof(ev)); /* 时间戳留 0，内核会填 */
    ev.type = type;
    ev.code = code;
    ev.value = value;
    if (write(fd, &ev, sizeof(ev)) != (ssize_t)sizeof(ev)) {
        die("write");
    }
}

static void syn(void) { emit(EV_SYN, SYN_REPORT, 0); }

static void setup_abs(uint16_t code, int32_t min, int32_t max) {
    struct uinput_abs_setup abs_setup;
    memset(&abs_setup, 0, sizeof(abs_setup));
    abs_setup.code = code;
    abs_setup.absinfo.minimum = min;
    abs_setup.absinfo.maximum = max;
    if (ioctl(fd, UI_ABS_SETUP, &abs_setup) < 0) {
        die("UI_ABS_SETUP");
    }
}

static void create_device(const char *name) {
    fd = open(DEV_PATH, O_WRONLY | O_NONBLOCK);
    if (fd < 0) {
        die("open " DEV_PATH);
    }

    if (ioctl(fd, UI_SET_EVBIT, EV_KEY) < 0) die("UI_SET_EVBIT-EV_KEY");
    if (ioctl(fd, UI_SET_EVBIT, EV_ABS) < 0) die("UI_SET_EVBIT-EV_ABS");
    if (ioctl(fd, UI_SET_EVBIT, EV_SYN) < 0) die("UI_SET_EVBIT-EV_SYN");
    if (ioctl(fd, UI_SET_KEYBIT, BTN_TOUCH) < 0) die("UI_SET_KEYBIT");

    setup_abs(ABS_MT_SLOT, 0, 9);
    setup_abs(ABS_MT_TRACKING_ID, 0, 65535);
    setup_abs(ABS_MT_POSITION_X, 0, COORD_MAX);
    setup_abs(ABS_MT_POSITION_Y, 0, COORD_MAX);
    setup_abs(ABS_MT_TOUCH_MAJOR, 0, 255);

    /* 让这个设备被识别成「直接输入」（触摸屏），而不是数位板 */
    if (ioctl(fd, UI_SET_PROPBIT, INPUT_PROP_DIRECT) < 0) {
        /* 老内核可能不支持，降级继续 */
        fprintf(stderr, "uinput_touch: warning: UI_SET_PROPBIT failed\n");
    }

    struct uinput_setup setup;
    memset(&setup, 0, sizeof(setup));
    setup.id.bustype = BUS_VIRTUAL;
    setup.id.vendor = 0x0001;
    setup.id.product = 0x0001;
    setup.id.version = 0x0100;
    snprintf(setup.name, UINPUT_MAX_NAME_SIZE, "%s", name);
    if (ioctl(fd, UI_DEV_SETUP, &setup) < 0) die("UI_DEV_SETUP");
    if (ioctl(fd, UI_DEV_CREATE) < 0) die("UI_DEV_CREATE");

    /* 给输入子系统一点时间枚举出新设备 */
    usleep(120 * 1000);
}

static int to_abs_x(int v) {
    if (px_w <= 0) return v;
    if (v < 0) v = 0;
    if (v >= px_w) v = px_w - 1;
    return (int)((long)v * COORD_MAX / (px_w - 1));
}

static int to_abs_y(int v) {
    if (px_h <= 0) return v;
    if (v < 0) v = 0;
    if (v >= px_h) v = px_h - 1;
    return (int)((long)v * COORD_MAX / (px_h - 1));
}

static void down(int slot, int x, int y);
static void move(int slot, int x, int y);
static void up(int slot);

static void handle_line(char *line) {
    int sx, sy, slot;
    if (line[0] == 'q' || line[0] == 'Q') return;
    if (line[0] == 'd' || line[0] == 'D') {
        if (sscanf(line + 1, "%d %d %d", &slot, &sx, &sy) == 3) down(slot, sx, sy);
    } else if (line[0] == 'm' || line[0] == 'M') {
        if (sscanf(line + 1, "%d %d %d", &slot, &sx, &sy) == 3) move(slot, sx, sy);
    } else if (line[0] == 'u' || line[0] == 'U') {
        if (sscanf(line + 1, "%d", &slot) == 1) up(slot);
    }
}

static void down(int slot, int x, int y) {
    emit(EV_ABS, ABS_MT_SLOT, slot);
    emit(EV_ABS, ABS_MT_TRACKING_ID, slot + 1);
    emit(EV_ABS, ABS_MT_POSITION_X, to_abs_x(x));
    emit(EV_ABS, ABS_MT_POSITION_Y, to_abs_y(y));
    emit(EV_ABS, ABS_MT_TOUCH_MAJOR, 6);
    syn();
}

static void move(int slot, int x, int y) {
    emit(EV_ABS, ABS_MT_SLOT, slot);
    emit(EV_ABS, ABS_MT_POSITION_X, to_abs_x(x));
    emit(EV_ABS, ABS_MT_POSITION_Y, to_abs_y(y));
    syn();
}

static void up(int slot) {
    emit(EV_ABS, ABS_MT_SLOT, slot);
    emit(EV_ABS, ABS_MT_TRACKING_ID, -1);
    syn();
}

int main(int argc, char **argv) {
    const char *name = "lvc-touch";
    const char *script = NULL;
    char cmd[64];
    int i;

    for (i = 1; i < argc; i++) {
        if (strcmp(argv[i], "-p") == 0 && i + 2 < argc) {
            px_w = atoi(argv[++i]);
            px_h = atoi(argv[++i]);
        } else if (strcmp(argv[i], "-c") == 0 && i + 1 < argc) {
            script = argv[++i];
        } else if (argv[i][0] != '-') {
            name = argv[i];
        }
    }

    create_device(name);
    fprintf(stderr, "uinput_touch: device \"%s\" ready%s\n", name,
            px_w > 0 ? " (pixel mode)" : "");
    printf("ready\n");
    fflush(stdout);

    if (script != NULL) {
        char *copy = strdup(script);
        char *tok = strtok(copy, ";");
        while (tok != NULL) {
            handle_line(tok);
            tok = strtok(NULL, ";");
        }
        free(copy);
        printf("done\n");
        fflush(stdout);
    } else {
        while (fgets(cmd, sizeof(cmd), stdin) != NULL) {
            handle_line(cmd);
            printf("ok\n");
            fflush(stdout);
        }
    }

    ioctl(fd, UI_DEV_DESTROY);
    close(fd);
    return 0;
}
