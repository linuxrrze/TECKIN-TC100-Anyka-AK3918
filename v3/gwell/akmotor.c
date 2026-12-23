// SPDX-License-Identifier: GPL-2.0
/*
 * akmotor — tiny userspace PTZ control for the ak39-motor driver.
 *
 * The motor driver (patches/kernel-6.18/series-gwell) exposes NO sysfs and
 * NO read/write command channel: control is ioctl-only on two misc char
 * devices created by misc_register() with the DT `label` as the node name:
 *     /dev/ak-motor0   motor_h  (pan,  phase gpios 65 66 67 6)
 *     /dev/ak-motor1   motor_v  (tilt, phase gpios 7 8 9 68)
 * The ioctls use magic 'm' and carry a pointer to an int (get_user()):
 *     _IOW('m',11,int)  SET_ANG_SPEED      speed 1..200
 *     _IOW('m',13,int)  TURN_CLKWISE       arg = number of steps
 *     _IOW('m',14,int)  TURN_ANTICLKWISE   arg = number of steps
 *     _IOW('m',16,int)  TURN_STOP
 * A shell CGI cannot issue an ioctl, so this helper is the bridge that
 * motor.cgi execs.
 *
 * Usage:  akmotor <pan|tilt> <left|right|up|down|stop> [steps] [speed]
 *   steps default 64, clamped 1..4096 ; speed optional, clamped 1..200.
 * Axis/direction mapping is PER-UNIT (see the block near the top of main()).
 * On this TC100 the nodes are wired to the opposite axes from the stock RE and
 * each axis is reversed; measured on-unit:
 *   /dev/ak-motor0 (phases 65/66/67/6) = TILT (cw=down, acw=up)
 *   /dev/ak-motor1 (phases 7/8/9/68)   = PAN  (cw=left, acw=right)
 * Exit 0 on success; prints "ok axis=.. action=.. steps=.." to stdout.
 *
 * Build (static, uClibc armv5):
 *   $TC/arm-buildroot-linux-uclibcgnueabi-gcc -O2 -static -o akmotor akmotor.c
 */
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <fcntl.h>
#include <unistd.h>
#include <errno.h>
#include <poll.h>
#include <sys/ioctl.h>

#ifndef _IOW
#include <linux/ioctl.h>
#endif

#define AK_MOTOR_IOC_MAGIC        'm'
#define AK_MOTOR_SET_ANG_SPEED    _IOW(AK_MOTOR_IOC_MAGIC, 11, int)
#define AK_MOTOR_TURN_CLKWISE     _IOW(AK_MOTOR_IOC_MAGIC, 13, int)
#define AK_MOTOR_TURN_ANTICLKWISE _IOW(AK_MOTOR_IOC_MAGIC, 14, int)
#define AK_MOTOR_TURN_STOP        _IOW(AK_MOTOR_IOC_MAGIC, 16, int)

/* event bit reported by the driver's read()/poll() completion channel */
#define AK_MOTOR_EVENT_STOP       (1 << 2)

/* payload of a driver read(): struct notify_data { int hit_num, event, remain_steps; } */
struct notify_data { int hit_num; int event; int remain_steps; };

/*
 * Wait for the commanded move to finish before we close the fd.
 *
 * This is REQUIRED on the ak39-motor driver: the move is stepped by an
 * in-kernel hrtimer that references per-open state, and closing the fd tears
 * that state down. If the tool exits the instant the ioctl returns (as it used
 * to), release() fires before the first 58 ms tick and the move is cancelled
 * with zero steps driven -- the exact "ioctl ok, motor never moves" bug.
 * Holding the fd open until the STOP event keeps the move alive to completion.
 *
 * Set AKMOTOR_NOWAIT=1 to skip the wait (only safe once the driver is fixed to
 * run moves independently of the fd lifetime -- e.g. for the web CGI).
 */
static int wait_for_stop(int fd, int steps)
{
	/* generous cap: worst case ~200 ms/step (slowest speed) + slack */
	long budget_ms = (long)steps * 250 + 3000;
	struct pollfd pfd;

	pfd.fd = fd;
	pfd.events = POLLIN;

	while (budget_ms > 0) {
		int chunk = budget_ms > 5000 ? 5000 : (int)budget_ms;
		int r = poll(&pfd, 1, chunk);

		if (r < 0) {
			if (errno == EINTR)
				continue;
			return -1;
		}
		if (r == 0) {
			budget_ms -= chunk;
			continue;
		}
		if (pfd.revents & POLLIN) {
			struct notify_data nd;
			ssize_t n = read(fd, &nd, sizeof(nd));

			if (n == (ssize_t)sizeof(nd) &&
			    (nd.event & AK_MOTOR_EVENT_STOP))
				return 0;	/* done */
			/* spurious wake / partial -- keep waiting */
		}
	}
	return 1;	/* timed out */
}

/*
 * Nodes are named by the driver's DT label. On the TC100 as-built the two
 * motors are wired to the OPPOSITE nodes from the stock mapping, and each axis
 * runs reversed. Measured on-unit (camera's own point of view):
 *   /dev/ak-motor0 (phases 65/66/67/6) -> TILT:  cw = down,  acw = up
 *   /dev/ak-motor1 (phases 7/8/9/68)   -> PAN :  cw = left,  acw = right
 * A future unit that behaves differently: re-measure with
 *   akmotor <axis> <dir> 400 3
 * and adjust the axis/action mapping in main() (this is the only place to touch).
 */
#define DEV_MOTOR0 "/dev/ak-motor0"	/* physically TILT on this unit */
#define DEV_MOTOR1 "/dev/ak-motor1"	/* physically PAN  on this unit */

#define STEPS_DEFAULT 64
#define STEPS_MAX     4096
#define SPEED_MIN     1
#define SPEED_MAX     200

static int usage(void)
{
	fprintf(stderr,
		"usage: akmotor <pan|tilt> <left|right|up|down|stop> [steps] [speed]\n");
	return 2;
}

int main(int argc, char **argv)
{
	const char *axis, *action, *dev;
	int fd, steps = STEPS_DEFAULT, speed = 0, cmd = 0, arg, is_pan;

	if (argc < 3)
		return usage();

	axis = argv[1];
	action = argv[2];

	if (!strcmp(axis, "pan") || !strcmp(axis, "h") || !strcmp(axis, "0")) {
		dev = DEV_MOTOR1;	/* ak-motor1 is physically the pan motor */
		is_pan = 1;
	} else if (!strcmp(axis, "tilt") || !strcmp(axis, "v") || !strcmp(axis, "1")) {
		dev = DEV_MOTOR0;	/* ak-motor0 is physically the tilt motor */
		is_pan = 0;
	} else {
		return usage();
	}

	if (argc >= 4) {
		steps = atoi(argv[3]);
		if (steps < 1)
			steps = 1;
		if (steps > STEPS_MAX)
			steps = STEPS_MAX;
	}
	if (argc >= 5) {
		speed = atoi(argv[4]);
		if (speed < SPEED_MIN)
			speed = SPEED_MIN;
		if (speed > SPEED_MAX)
			speed = SPEED_MAX;
	}

	/* map action -> ioctl, rejecting an axis/action mismatch */
	if (!strcmp(action, "stop")) {
		cmd = AK_MOTOR_TURN_STOP;
	} else if (is_pan && !strcmp(action, "right")) {
		cmd = AK_MOTOR_TURN_ANTICLKWISE;	/* pan right  = ak-motor1 acw */
	} else if (is_pan && !strcmp(action, "left")) {
		cmd = AK_MOTOR_TURN_CLKWISE;		/* pan left   = ak-motor1 cw  */
	} else if (!is_pan && !strcmp(action, "up")) {
		cmd = AK_MOTOR_TURN_ANTICLKWISE;	/* tilt up    = ak-motor0 acw */
	} else if (!is_pan && !strcmp(action, "down")) {
		cmd = AK_MOTOR_TURN_CLKWISE;		/* tilt down  = ak-motor0 cw  */
	} else {
		return usage();
	}

	fd = open(dev, O_RDWR);
	if (fd < 0) {
		fprintf(stderr, "akmotor: open %s: %s\n", dev, strerror(errno));
		return 1;
	}

	if (speed > 0) {
		arg = speed;
		if (ioctl(fd, AK_MOTOR_SET_ANG_SPEED, &arg) < 0)
			fprintf(stderr, "akmotor: set speed: %s\n", strerror(errno));
	}

	arg = steps;
	if (ioctl(fd, cmd, &arg) < 0) {
		fprintf(stderr, "akmotor: ioctl %s: %s\n", action, strerror(errno));
		close(fd);
		return 1;
	}

	/*
	 * Keep the fd open until the move completes. A "stop" is instantaneous
	 * and has nothing to wait for. AKMOTOR_NOWAIT=1 opts out (fire-and-forget,
	 * only correct on a driver that outlives the fd).
	 */
	if (strcmp(action, "stop") != 0 && !getenv("AKMOTOR_NOWAIT")) {
		int w = wait_for_stop(fd, steps);

		if (w < 0)
			fprintf(stderr, "akmotor: wait: %s\n", strerror(errno));
		else if (w > 0)
			fprintf(stderr, "akmotor: wait: timed out before STOP\n");
	}

	close(fd);
	if (!strcmp(action, "stop"))
		printf("ok axis=%s action=stop\n", axis);
	else if (speed > 0)
		printf("ok axis=%s action=%s steps=%d speed=%d\n",
		       axis, action, steps, speed);
	else
		printf("ok axis=%s action=%s steps=%d\n", axis, action, steps);
	return 0;
}
