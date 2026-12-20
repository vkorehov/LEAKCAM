/*
 * The cameras' focus motors (DESIGN.md 5.3.31): each motorised-focus OV5647 module moves its lens with a voice coil
 * driven by a DW9714 (a 10-bit current sink) on that camera's own I2C bus, beside the sensor.
 */
#ifndef LEAKCAM_VCM_H
#define LEAKCAM_VCM_H

#define VCM_CODE_MAX 1023               /* the coil current's code: 0 = no current, the lens at rest */

/* each camera's bus opened and its driver asked; the bit mask of the cameras whose driver answers (bit slot). Once:
 * later calls give the same mask */
unsigned vcm_open(void);
/* a camera's lens to this code (0..VCM_CODE_MAX), always reached from below (a move down goes by the rest, 60 ms):
 * one code, one place. 0; 1: there by the rest (the lens fell and rose: frames for longer are not to be used, job.c
 * AF_REST); -1: no driver on that camera or the write failed */
int vcm_set(unsigned slot, unsigned code);

#endif
