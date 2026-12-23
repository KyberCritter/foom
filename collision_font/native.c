/* Copyright (c) 2026 Scott Ratchford. MIT; see LICENSE.
 * Controlled harness, linked at test time to the local unmodified Doom objects.
 * It intentionally places the player in a fixture and overrides one ceiling;
 * this is NOT a gameplay run or a claim about legal teleportation.
 */
#include <stdio.h>
#include <stdlib.h>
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
    char *files[2]; int output, x, h, ok; fixed_t fx, fy, floorz, ceilingz;
    mobj_t *player; line_t *door;
    if (argc != 2) return 2;
    files[0] = argv[1]; files[1] = NULL;
    myargc = 1; myargv = argv;
    output = dup(1); fflush(stdout); dup2(2, 1);
    Z_Init(); W_InitMultipleFiles(files); gamemode = shareware;
    R_Init(); P_Init(); M_ClearRandom(); playeringame[0] = true;
    S_Init(8,8); HU_Init(); ST_Init(); ticdup = 1; G_InitNew(sk_medium, 1, 1);
    player = players[0].mo; door = &lines[151];
    if (door->v1->x != door->v2->x || !door->backsector ||
        door->backsector != &sectors[4] || player->radius != 16*FRACUNIT ||
        player->height != 56*FRACUNIT || player->z != sectors[4].floorheight) {
        fprintf(stderr, "unexpected controlled fixture\n"); return 3;
    }
    P_UnsetThingPosition(player);
    player->x = door->v1->x - 3*player->radius;
    player->y = (door->v1->y / 2) + (door->v2->y / 2);
    P_SetThingPosition(player);
    fx=player->x; fy=player->y; floorz=player->floorz; ceilingz=player->ceilingz;
    fflush(stdout); dup2(output, 1);
    while (scanf("%d %d", &x, &h) == 2) {
        if (h < 0 || h > 68 || x < fx || x >= door->v1->x) return 4;
        sectors[4].ceilingheight = h * FRACUNIT;
        ok = P_TryMove(player, (fixed_t)x, fy);
        printf("%d\n", ok);
        if (ok) {
            P_UnsetThingPosition(player);
            player->x=fx; player->y=fy; player->floorz=floorz; player->ceilingz=ceilingz;
            P_SetThingPosition(player);
        }
    }
    return 0;
}
