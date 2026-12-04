#define _GNU_SOURCE
#include <errno.h>
#include <fcntl.h>
#include <lastlog.h>
#include <stdint.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <sys/types.h>
#include <unistd.h>
#include <utmp.h>

_Static_assert(sizeof(struct utmp) == 384,
    "expected the x86-64 glibc utmp ABI to be 384 bytes");
_Static_assert(sizeof(struct lastlog) == 292,
    "expected the x86-64 glibc lastlog ABI to be 292 bytes");

static int
check_utmp(const char *username)
{
	struct utmp entry;
	ssize_t n;
	int fd, found = 0;

	if ((fd = open("/var/run/utmp", O_RDONLY)) == -1) {
		perror("open /var/run/utmp");
		return 2;
	}
	while ((n = read(fd, &entry, sizeof(entry))) == (ssize_t)sizeof(entry)) {
		if (entry.ut_type == USER_PROCESS &&
		    strncmp(entry.ut_user, username, sizeof(entry.ut_user)) == 0)
			found = 1;
	}
	if (n != 0) {
		fprintf(stderr, "utmp contains a partial glibc utmp record\n");
		close(fd);
		return 2;
	}
	close(fd);
	return found ? 0 : 1;
}

static int
check_wtmp(const char *username)
{
	struct utmp entry;
	ssize_t n;
	int fd, found = 0;

	if ((fd = open("/var/log/wtmp", O_RDONLY)) == -1) {
		perror("open /var/log/wtmp");
		return 2;
	}
	while ((n = read(fd, &entry, sizeof(entry))) == (ssize_t)sizeof(entry)) {
		if (entry.ut_type == USER_PROCESS &&
		    strncmp(entry.ut_user, username, sizeof(entry.ut_user)) == 0)
			found = 1;
	}
	if (n != 0) {
		fprintf(stderr, "wtmp contains a partial glibc utmp record\n");
		close(fd);
		return 2;
	}
	close(fd);
	return found ? 0 : 1;
}

static int
check_lastlog(const char *uid_text)
{
	struct lastlog entry;
	char *end;
	unsigned long uid;
	ssize_t n;
	off_t offset;
	int fd;

	errno = 0;
	uid = strtoul(uid_text, &end, 10);
	if (errno != 0 || *uid_text == '\0' || *end != '\0') {
		fprintf(stderr, "invalid uid: %s\n", uid_text);
		return 2;
	}
	offset = (off_t)uid * (off_t)sizeof(entry);
	if ((fd = open("/var/log/lastlog", O_RDONLY)) == -1) {
		perror("open /var/log/lastlog");
		return 2;
	}
	n = pread(fd, &entry, sizeof(entry), offset);
	close(fd);
	if (n == -1) {
		perror("pread /var/log/lastlog");
		return 2;
	}
	return n == (ssize_t)sizeof(entry) && entry.ll_time != 0 ? 0 : 1;
}

int
main(int argc, char **argv)
{
	if (argc != 3) {
		fprintf(stderr, "usage: %s utmp USER | wtmp USER | lastlog UID\n", argv[0]);
		return 2;
	}
	if (strcmp(argv[1], "utmp") == 0)
		return check_utmp(argv[2]);
	if (strcmp(argv[1], "wtmp") == 0)
		return check_wtmp(argv[2]);
	if (strcmp(argv[1], "lastlog") == 0)
		return check_lastlog(argv[2]);
	fprintf(stderr, "unknown accounting file: %s\n", argv[1]);
	return 2;
}
