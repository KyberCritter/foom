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

static fixed_t *initial_ceilings;
static int observe;

static void observations(void) {
    player_t *p = &players[0];
    thinker_t *t;
    int alive = 0, enemy_health = 0, i, first = 1;
    for (t = thinkercap.next; t != &thinkercap; t = t->next) {
        if (t->function.acp1 == (actionf_p1) P_MobjThinker) {
            mobj_t *m = (mobj_t *)t;
            if ((m->flags & MF_COUNTKILL) && m->health > 0) {
                alive++;
                enemy_health += m->health;
            }
        }
    }
    printf(",\"health\":%d,\"armor\":%d,\"bullets\":%d,\"kills\":%d,"
           "\"items\":%d,\"playerstate\":%d,\"enemies_alive\":%d,"
           "\"enemy_health\":%d,\"cheats\":%d,\"episode\":%d,\"map\":%d,\"skill\":%d,"
           "\"exit_pending\":%s,\"ceilings_changed\":[",
           p->health, p->armorpoints, p->ammo[am_clip], p->killcount,
           p->itemcount, p->playerstate, alive, enemy_health,
           p->cheats, gameepisode, gamemap, gameskill + 1,
           gameaction == ga_completed ? "true" : "false");
    for (i = 0; i < numsectors; i++) {
        if (sectors[i].ceilingheight != initial_ceilings[i]) {
            printf("%s[%d,%d]", first ? "" : ",", i, sectors[i].ceilingheight);
            first = 0;
        }
    }
    printf("],\"enemies\":[");
    first = 1;
    for (t = thinkercap.next; t != &thinkercap; t = t->next) {
        if (t->function.acp1 == (actionf_p1) P_MobjThinker) {
            mobj_t *m = (mobj_t *)t;
            if ((m->flags & MF_COUNTKILL) && m->health > 0) {
                printf("%s[%d,%d,%d,%d]", first ? "" : ",",
                       m->type, m->x, m->y, m->health);
                first = 0;
            }
        }
    }
    printf("]");
}

int main(int argc, char **argv) {
    char *files[2]; size_t i; int output;
    if (argc != 3 || strspn(argv[2], "wWsSfaAdDqeu.") != strlen(argv[2])) {
        fprintf(stderr, "usage: oracle WAD COMMANDS (w/s move, a/d strafe, uppercase runs, q/e turn, u use, f fire, . idle)\n"); return 2;
    }
    files[0] = argv[1]; files[1] = NULL;
    myargc = 1; myargv = argv;
    output = dup(1); fflush(stdout); dup2(2, 1);
    Z_Init(); W_InitMultipleFiles(files); gamemode = shareware;
    R_Init(); P_Init(); M_ClearRandom(); playeringame[0] = true;
    S_Init(8, 8); HU_Init(); ST_Init(); ticdup = 1; G_InitNew(sk_medium, 1, 1);
    observe = getenv("ORACLE_OBSERVE") && !strcmp(getenv("ORACLE_OBSERVE"), "1");
    initial_ceilings = malloc(numsectors * sizeof(*initial_ceilings));
    if (!initial_ceilings) { fprintf(stderr, "out of memory\n"); return 1; }
    for (i = 0; i < (size_t)numsectors; i++) initial_ceilings[i] = sectors[i].ceilingheight;
    fflush(stdout); dup2(output, 1);
    for (i=0; i<=strlen(argv[2]); i++) {
        mobj_t *m = players[0].mo;
        printf("{\"tick\":%zu,\"command\":", i);
        if (i) printf("\"%c\"", argv[2][i-1]); else printf("null");
        printf(",\"x\":%d,\"y\":%d,\"z\":%d,\"momx\":%d,\"momy\":%d,\"momz\":%d,\"angle\":%u,\"subsector\":%td", m->x,m->y,m->z,m->momx,m->momy,m->momz,m->angle,m->subsector-subsectors);
        if (observe) observations();
        printf("}\n");
        if (i == strlen(argv[2]) || gameaction == ga_completed) break;
        memset(&netcmds[0][gametic % BACKUPTICS], 0, sizeof(ticcmd_t));
        if (argv[2][i]=='w') netcmds[0][gametic % BACKUPTICS].forwardmove=25;
        if (argv[2][i]=='s') netcmds[0][gametic % BACKUPTICS].forwardmove=-25;
        if (argv[2][i]=='W') netcmds[0][gametic % BACKUPTICS].forwardmove=50;
        if (argv[2][i]=='S') netcmds[0][gametic % BACKUPTICS].forwardmove=-50;
        if (argv[2][i]=='f') netcmds[0][gametic % BACKUPTICS].buttons=BT_ATTACK;
        if (argv[2][i]=='u') netcmds[0][gametic % BACKUPTICS].buttons=BT_USE;
        if (argv[2][i]=='a') netcmds[0][gametic % BACKUPTICS].sidemove=-24;
        if (argv[2][i]=='d') netcmds[0][gametic % BACKUPTICS].sidemove=24;
        if (argv[2][i]=='A') netcmds[0][gametic % BACKUPTICS].sidemove=-40;
        if (argv[2][i]=='D') netcmds[0][gametic % BACKUPTICS].sidemove=40;
        if (argv[2][i]=='q') netcmds[0][gametic % BACKUPTICS].angleturn=640;
        if (argv[2][i]=='e') netcmds[0][gametic % BACKUPTICS].angleturn=-640;
        G_Ticker(); gametic++;
    }
    return 0;
}
