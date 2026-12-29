/* ABOUTME: LD_PRELOAD library that opens /dev/nvidiactl and /dev/nvidiaN in a helper process and receives the fd over SCM_RIGHTS.
 * ABOUTME: Reproduces the Chromium GPU sandbox. Build: gcc -shared -fPIC -O2 -o brokered_open.so brokered_open.c -ldl
 *
 * Run a GPU program under it, for example:
 *   LD_PRELOAD=./brokered_open.so python3 cuda_check.py
 * BROKERED_OPEN_AFTER=N leaves the first N opens direct, as a program that
 * enters its sandbox after GPU initialisation does. The count goes to stderr
 * at exit; a run with 0 brokered opens tested nothing.
 */
#define _GNU_SOURCE
#include <dlfcn.h>
#include <errno.h>
#include <fcntl.h>
#include <pthread.h>
#include <stdarg.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <sys/prctl.h>
#include <sys/socket.h>
#include <sys/syscall.h>
#include <signal.h>
#include <unistd.h>

struct request { int flags; char path[60]; };
static int channel = -1, owner, opens, brokered;
static pthread_mutex_t lock = PTHREAD_MUTEX_INITIALIZER;

static int direct_open(const char *path, int flags, int mode)
{
	return syscall(SYS_openat, AT_FDCWD, path, flags, mode);
}

static int transfer(int sock, int *fd, int *err, int sending)
{
	union { char buf[CMSG_SPACE(sizeof(int))]; struct cmsghdr align; } control = {0};
	struct iovec iov = { err, sizeof(*err) };
	struct msghdr msg = { .msg_iov = &iov, .msg_iovlen = 1 };
	struct cmsghdr *c;

	if (!sending || *fd >= 0) {
		msg.msg_control = control.buf;
		msg.msg_controllen = sizeof(control.buf);
	}
	if (sending) {
		if (*fd >= 0) {
			c = CMSG_FIRSTHDR(&msg);
			c->cmsg_level = SOL_SOCKET;
			c->cmsg_type = SCM_RIGHTS;
			c->cmsg_len = CMSG_LEN(sizeof(int));
			memcpy(CMSG_DATA(c), fd, sizeof(int));
		}
		return sendmsg(sock, &msg, 0) == sizeof(*err) ? 0 : -1;
	}
	if (recvmsg(sock, &msg, MSG_CMSG_CLOEXEC) != sizeof(*err))
		return -1;
	c = CMSG_FIRSTHDR(&msg);
	*fd = -1;
	if (c && c->cmsg_type == SCM_RIGHTS)
		memcpy(fd, CMSG_DATA(c), sizeof(int));
	return 0;
}

__attribute__((constructor)) static void start_helper(void)
{
	int pair[2];

	if (socketpair(AF_UNIX, SOCK_SEQPACKET | SOCK_CLOEXEC, 0, pair))
		abort();
	owner = getpid();
	if (!fork()) {
		struct request r;

		prctl(PR_SET_PDEATHSIG, SIGKILL);
		close(pair[0]);
		while (read(pair[1], &r, sizeof(r)) == sizeof(r)) {
			int fd = direct_open(r.path, r.flags, 0), err = fd < 0 ? errno : 0;

			if (transfer(pair[1], &fd, &err, 1))
				break;
			if (fd >= 0)
				close(fd);
		}
		_exit(0);
	}
	close(pair[1]);
	channel = pair[0];
}

__attribute__((destructor)) static void report(void)
{
	if (getpid() == owner)
		fprintf(stderr, "brokered opens: %d of %d\n", brokered, opens);
}

static int open_path(const char *path, int flags, int mode)
{
	const char *after = getenv("BROKERED_OPEN_AFTER");
	struct request r = { .flags = flags };
	int fd = -1, err = EIO, gpu;

	gpu = path && (!strcmp(path, "/dev/nvidiactl") ||
		       (!strncmp(path, "/dev/nvidia", 11) && path[11] >= '0' && path[11] <= '9'));
	if (!gpu || getpid() != owner)
		return direct_open(path, flags, mode);
	pthread_mutex_lock(&lock);
	if (opens++ < (after ? atoi(after) : 0)) {
		pthread_mutex_unlock(&lock);
		return direct_open(path, flags, mode);
	}
	snprintf(r.path, sizeof(r.path), "%s", path);
	if (write(channel, &r, sizeof(r)) == sizeof(r) && !transfer(channel, &fd, &err, 0) && fd >= 0)
		brokered++;
	pthread_mutex_unlock(&lock);
	if (fd < 0)
		errno = err;
	return fd;
}

#define MODE_ARG(flags) ({ int m_ = 0; if ((flags) & (O_CREAT | __O_TMPFILE)) { va_list a_; va_start(a_, flags); m_ = va_arg(a_, int); va_end(a_); } m_; })
int open(const char *path, int flags, ...) { return open_path(path, flags, MODE_ARG(flags)); }
int open64(const char *path, int flags, ...) { return open_path(path, flags | O_LARGEFILE, MODE_ARG(flags)); }
int openat(int dir, const char *path, int flags, ...)
{
	int mode = MODE_ARG(flags);

	return path[0] == '/' ? open_path(path, flags, mode) : syscall(SYS_openat, dir, path, flags, mode);
}
int openat64(int dir, const char *path, int flags, ...)
{
	int mode = MODE_ARG(flags);

	return path[0] == '/' ? open_path(path, flags | O_LARGEFILE, mode) : syscall(SYS_openat, dir, path, flags | O_LARGEFILE, mode);
}
