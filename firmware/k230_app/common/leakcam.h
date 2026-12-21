/* the program's log lines, shared by its parts (leakcam.c) */
#ifndef LEAKCAM_H
#define LEAKCAM_H

#include <stdbool.h>
#include <stddef.h>
#include <stdint.h>

/* "leakcam: <text>" on the console */
void logmsg(const char *fmt, ...);
/* the program's failure: one "leakcam: FATAL: ..." line, then it ends (leakcam.c) */
void fatal(const char *fmt, ...) __attribute__((noreturn, format(printf, 1, 2)));
extern volatile bool alloc_fail_next;  /* alloc.c: the test token `nomem` */
/* a step, with its time since boot and the heap growth: "leakcam: <step>: t <ms>, heap +<B>" */
void step(const char *what);
void mem_note(const char *what);       /* the kernel's free memory, one line */
/* one line to the phone on the cable (the newline added), from any thread; false: not all of it went */
bool usb_line(const char *s);

#endif
