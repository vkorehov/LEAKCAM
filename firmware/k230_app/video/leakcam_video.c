/*
 * leakcam: the K230 program of the video image (RT-Smart user space; DESIGN.md 5.3.14), started at boot through
 * RTT_AUTO_EXEC_CMD like the normal image's (main/leakcam.c). The boot stage loads this image when the BL616 asks for
 * it at the K230's start (k230_session.c: a video for the server); the BL616 starts the normal image again after the
 * video's SENT.
 *
 * Only the video: READY, the WAKE, then the BL616's SHOOT taken and sent (video.c), its WIFI and SENT through this
 * loop, STATUS every minute. No leak check, no pictures, no focus session, no USB relay, no image update: a CHECK or a
 * cable line that arrives here is logged and left to the BL616's own time limits (its next session is the normal
 * image's). The heartbeat, the link, the battery and the clock: common/link.h.
 */
#include <poll.h>
#include <stdbool.h>
#include <string.h>

#include "bridge.h"
#include "leakcam.h"
#include "leakcam_version.h"   /* written by install.sh: firmware/VERSION + the commit */
#include "link.h"
#include "video.h"

#define VERSION LEAKCAM_VERSION "+video"   /* in STATUS and the uploads: which image answered */

int main(void)
{
    struct link_frame f;
    link_up(VERSION, &f);
    video_start(VERSION);
    for (;;) {
        link_status(false);
        while (link_next(&f, 0)) {
            if (!strcmp(f.cmd, "STATUS"))       /* asked now (the unplug): the battery read and sent at once */
                link_status(true);
            else if (!strcmp(f.cmd, "SHOOT"))
                video_request(f.arg);
            else
                logmsg("video image: %s not taken (the normal image's)", f.cmd);
        }
        if (bridge_wanted())                    /* the upload: the BL616's Wi-Fi bridge for this session */
            bridge_answer(link_cmd("WIFI", NULL) == LINK_ACKED);
        char done[48];
        if (video_result(done, sizeof(done)) && link_cmd("SENT", done) != LINK_ACKED)
            logmsg("SENT not answered");
        struct pollfd p = { .fd = link_poll_fd(), .events = POLLIN };
        (void)poll(&p, 1, 100);                 /* a frame, or the next look at the thread's wishes */
    }
}
