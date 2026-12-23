/* MIT, copyright (c) 2026 Scott Ratchford.
 * Isolated fixture using the original psprite, gunshot, damage, mobj thinker
 * and random routines. Hooks replace sight/hit geometry, AI and audio. */
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include "doomdef.h"
#include "d_event.h"
#include "p_local.h"
#include "p_pspr.h"
#include "info.h"

extern int prndindex;
extern mobj_t *linetarget;
extern void P_MovePsprites(player_t *);
extern void P_SetupPsprites(player_t *);
extern void P_MobjThinker(mobj_t *);
extern void P_DamageMobj(mobj_t *, mobj_t *, mobj_t *, int);
extern int P_Random(void);
static mobj_t target, dropped;
fixed_t SceneAim(mobj_t *shooter, angle_t angle, fixed_t distance)
{
    linetarget = &target;
    return 0;
}
void SceneLine(mobj_t *shooter, angle_t angle, fixed_t distance, fixed_t slope, int damage)
{
    if (target.health > 0) P_DamageMobj(&target, NULL, NULL, damage);
}
void SceneNoise(mobj_t *target_, mobj_t *emitter) {}
void SceneSound(void *origin, int sound) {}
void SceneIdle(mobj_t *actor) {}
void SceneScream(mobj_t *actor) { (void)P_Random(); }
mobj_t *SceneSpawn(fixed_t x, fixed_t y, fixed_t z, mobjtype_t type)
{
    memset(&dropped, 0, sizeof dropped);
    return &dropped;
}

int main(int argc, char **argv)
{
    player_t player;
    mobj_t shooter;
    int i;
    if (argc != 2) return 2;
    memset(&player, 0, sizeof player);
    memset(&shooter, 0, sizeof shooter);
    memset(&target, 0, sizeof target);
    player.mo = &shooter;
    player.health = 100;
    player.readyweapon = wp_pistol;
    player.pendingweapon = wp_pistol;
    player.ammo[am_clip] = 50;
    shooter.player = &player;
    shooter.state = &states[S_PLAY];
    target.type = MT_POSSESSED;
    target.info = &mobjinfo[MT_POSSESSED];
    target.health = target.info->spawnhealth;
    target.flags = target.info->flags;
    /* A_Look is suppressed by the fixture, so initial non-pain state is
     * intentionally represented as undistinguished living. */
    target.state = &states[S_POSS_STND];
    target.tics = states[S_POSS_STND].tics;
    P_SetupPsprites(&player);
    prndindex = 0;
    for (i = 0; argv[1][i]; i++) {
        int before = player.ammo[am_clip], oldrng = prndindex;
        int wasdead = target.health <= 0;
        pspdef_t *p = &player.psprites[ps_weapon];
        char weapon[32];
        const char *phase;
        int actortics;
        if (argv[1][i] != 'f' && argv[1][i] != '.') return 2;
        player.cmd.buttons = argv[1][i] == 'f' ? BT_ATTACK : 0;
        P_MovePsprites(&player);
        if (wasdead) prndindex = oldrng; /* encounter resolver is closed */
        P_MobjThinker(&target);
        if (p->state == &states[S_PISTOLUP])
            snprintf(weapon, sizeof weapon, "up%d", (p->sy / FRACUNIT - 32) / 6);
        else if (p->state == &states[S_PISTOL])
            strcpy(weapon, "ready");
        else if (p->state >= &states[S_PISTOL1] && p->state <= &states[S_PISTOL4])
            snprintf(weapon, sizeof weapon, "p%d_%d",
                     (int)(p->state - &states[S_PISTOL1]) + 1, p->tics);
        else return 3;
        phase = "living";
        actortics = -1;
        if (target.state == &states[S_POSS_PAIN]) phase = "S_POSS_PAIN";
        else if (target.state == &states[S_POSS_PAIN2]) phase = "S_POSS_PAIN2";
        else if (target.state == &states[S_POSS_DIE1]) phase = "S_POSS_DIE1";
        else if (target.state == &states[S_POSS_DIE2]) phase = "S_POSS_DIE2";
        else if (target.state == &states[S_POSS_DIE3]) phase = "S_POSS_DIE3";
        else if (target.state == &states[S_POSS_DIE4]) phase = "S_POSS_DIE4";
        else if (target.state == &states[S_POSS_DIE5]) phase = "S_POSS_DIE5";
        if (strcmp(phase, "living")) actortics = target.tics;
        printf("%s %d %d %d %s %d %d\n", weapon, player.refire != 0,
               before != player.ammo[am_clip], target.health, phase, actortics, prndindex);
    }
    return 0;
}
