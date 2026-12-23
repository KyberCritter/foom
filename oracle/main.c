/* Copyright (c) 2026 Scott Ratchford. MIT license; see LICENSE. */
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
extern int dup(int); extern int dup2(int, int);
#include "doomdef.h"
#include "doomstat.h"
#include "d_net.h"
#include "g_game.h"
#include "p_local.h"
#include "r_main.h"
#include "w_wad.h"
#include "z_zone.h"
#include "m_random.h"
#include "m_argv.h"
#include "hu_stuff.h"
#include "st_stuff.h"
#include "s_sound.h"

int main(int argc, char **argv) {
    char *files[2]; size_t i; int output;
    if (argc != 3 || strspn(argv[2], "w.sf") != strlen(argv[2])) {
        fprintf(stderr, "usage: oracle WAD COMMANDS (w=forward, s=back, .=idle, f=fire)\n"); return 2;
    }
    files[0] = argv[1]; files[1] = NULL;
    myargc = 1; myargv = argv;
    output = dup(1); fflush(stdout); dup2(2, 1);
    Z_Init(); W_InitMultipleFiles(files); gamemode = shareware;
    R_Init(); P_Init(); M_ClearRandom(); playeringame[0] = true;
    S_Init(8, 8); HU_Init(); ST_Init(); ticdup = 1; G_InitNew(sk_medium, 1, 1);
    fflush(stdout); dup2(output, 1);
    for (i=0; i<=strlen(argv[2]); i++) {
        mobj_t *m = players[0].mo;
        printf("{\"tick\":%zu,\"command\":", i);
        if (i) printf("\"%c\"", argv[2][i-1]); else printf("null");
        printf(",\"x\":%d,\"y\":%d,\"z\":%d,\"momx\":%d,\"momy\":%d,\"momz\":%d,\"angle\":%u,\"subsector\":%td}\n", m->x,m->y,m->z,m->momx,m->momy,m->momz,m->angle,m->subsector-subsectors);
        if (i == strlen(argv[2])) break;
        memset(&netcmds[0][gametic % BACKUPTICS], 0, sizeof(ticcmd_t));
        if (argv[2][i]=='w') netcmds[0][gametic % BACKUPTICS].forwardmove=25;
        if (argv[2][i]=='s') netcmds[0][gametic % BACKUPTICS].forwardmove=-25;
        if (argv[2][i]=='f') netcmds[0][gametic % BACKUPTICS].buttons=BT_ATTACK;
        G_Ticker(); gametic++;
    }
    return 0;
}
