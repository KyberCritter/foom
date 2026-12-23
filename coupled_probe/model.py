# Copyright (c) 2026 Scott Ratchford. MIT; see LICENSE.
"""Pure-Python reference model for the 6-lane bidirectionally coupled FST.

Slot order per tick: (pos, door, weapon, enemy, pickup, hp).
Weapon is ordered ahead of Enemy so firing registers hits on the same tick.
Enemy is ordered ahead of HP so enemy attacks apply damage on the same tick.
Pickup is ordered ahead of HP so stepping onto the medkit heals on the same tick.
"""

COMMANDS = ('w', 's', 'a', 'd', 'q', 'e', 'u', 'f', '.')
FACINGS = ('E', 'N', 'W', 'S')
TILES = tuple(range(7))  # 0..6
DOOR_OPEN_TICKS = 20

POS_STATES = tuple(f'p{x}_{f}' for x in TILES for f in FACINGS) + ('p_win',)
DOOR_STATES = (
    ('d_closed', 'd_o1', 'd_o2')
    + tuple(f'd_open_{i}' for i in range(DOOR_OPEN_TICKS))
    + ('d_c1', 'd_c2')
)
WEAPON_STATES = ('w_ready', 'w_fire', 'w_cool1', 'w_cool2')
ENEMY_CDS = ('0', '1', '2', '3', 'atk')
ENEMY_STATES = ('e_dead',) + tuple(
    f'e_{ehp}_{cd}' for ehp in (1, 2, 3) for cd in ENEMY_CDS
)
PICKUP_STATES = ('pk_present', 'pk_just_got', 'pk_gone')
HP_STATES = tuple(f'hp_{i}' for i in range(11))

INITIAL_STATE = ('p0_E', 'd_closed', 'w_ready', 'e_3_0', 'pk_present', 'hp_6')

TURN_CCW = {'E': 'N', 'N': 'W', 'W': 'S', 'S': 'E'}
TURN_CW = {'E': 'S', 'S': 'W', 'W': 'N', 'N': 'E'}
DX_FORWARD = {'E': 1, 'W': -1, 'N': 0, 'S': 0}
DX_STRAFE_RIGHT = {'N': 1, 'S': -1, 'E': 0, 'W': 0}

DOOR_OPEN_SET = frozenset(f'd_open_{i}' for i in range(DOOR_OPEN_TICKS))
DOOR_CLOSED_LIKE = frozenset(('d_closed', 'd_c1', 'd_c2'))


def pos_xyf(pos):
    if pos == 'p_win':
        return None, None
    return int(pos[1]), pos[3]


def door_is_open(door):
    return door in DOOR_OPEN_SET


def pos_at_door(pos):
    x, _ = pos_xyf(pos)
    return x in (3, 4)


def pos_at_pickup(pos):
    x, _ = pos_xyf(pos)
    return x == 2


def pos_in_view(pos, door):
    x, _ = pos_xyf(pos)
    if x is None:
        return False
    return x in (4, 5, 6) or door_is_open(door)


def pos_aims_at_enemy(pos, door):
    x, f = pos_xyf(pos)
    if x is None or f != 'E' or x == 6:
        return False
    return x in (4, 5) or door_is_open(door)


def enemy_attacking(enemy):
    return enemy.endswith('_atk')


def step_pos(pos, door, hp, cmd):
    if hp == 'hp_0' or pos == 'p_win':
        return pos
    if cmd == 'u' and pos == 'p6_E':
        return 'p_win'
    x, f = pos_xyf(pos)
    if cmd == 'q':
        return f'p{x}_{TURN_CCW[f]}'
    if cmd == 'e':
        return f'p{x}_{TURN_CW[f]}'
    if cmd == 'w':
        dx = DX_FORWARD[f]
    elif cmd == 's':
        dx = -DX_FORWARD[f]
    elif cmd == 'd':
        dx = DX_STRAFE_RIGHT[f]
    elif cmd == 'a':
        dx = -DX_STRAFE_RIGHT[f]
    else:
        dx = 0
    if dx == 0:
        return pos
    nx = x + dx
    if nx < 0 or nx > 6:
        return pos
    if (x == 3 and nx == 4) or (x == 4 and nx == 3):
        if not door_is_open(door):
            return pos
    return f'p{nx}_{f}'


def step_door(door, pos_t, hp_prev, cmd):
    if cmd == 'u' and hp_prev != 'hp_0' and pos_at_door(pos_t) and door in DOOR_CLOSED_LIKE:
        return 'd_o1'
    if door == 'd_closed':
        return 'd_closed'
    if door == 'd_o1':
        return 'd_o2'
    if door == 'd_o2':
        return 'd_open_0'
    if door.startswith('d_open_'):
        i = int(door[7:])
        if i + 1 < DOOR_OPEN_TICKS:
            return f'd_open_{i + 1}'
        return 'd_c1'
    if door == 'd_c1':
        return 'd_c2'
    if door == 'd_c2':
        return 'd_closed'
    raise ValueError(f'unexpected door state: {door}')


def step_weapon(weapon, pos_t, hp_prev, cmd):
    if weapon == 'w_ready':
        if cmd == 'f' and hp_prev != 'hp_0' and pos_t != 'p_win':
            return 'w_fire'
        return 'w_ready'
    if weapon == 'w_fire':
        return 'w_cool1'
    if weapon == 'w_cool1':
        return 'w_cool2'
    if weapon == 'w_cool2':
        return 'w_ready'
    raise ValueError(f'unexpected weapon state: {weapon}')


def step_enemy(enemy, pos_t, door_t, weapon_t):
    if enemy == 'e_dead' or pos_t == 'p_win':
        return enemy
    _, ehp_s, cd = enemy.split('_')
    ehp = int(ehp_s)
    if weapon_t == 'w_fire' and pos_aims_at_enemy(pos_t, door_t):
        if ehp == 1:
            return 'e_dead'
        return f'e_{ehp - 1}_0'
    if pos_in_view(pos_t, door_t):
        next_cd = {'0': '1', '1': '2', '2': '3', '3': 'atk', 'atk': '0'}[cd]
        return f'e_{ehp}_{next_cd}'
    return f'e_{ehp}_0'


def step_pickup(pickup, pos_t, hp_prev):
    if pickup == 'pk_present' and pos_at_pickup(pos_t) and hp_prev != 'hp_0':
        return 'pk_just_got'
    if pickup == 'pk_present':
        return 'pk_present'
    return 'pk_gone'


def step_hp(hp, pos_t, enemy_t, pickup_t):
    if hp == 'hp_0' or pos_t == 'p_win':
        return hp
    val = int(hp[3:])
    if pickup_t == 'pk_just_got':
        val += 3
    if enemy_attacking(enemy_t):
        val -= 1
    val = max(0, min(10, val))
    return f'hp_{val}'


def step(state, cmd):
    if cmd not in COMMANDS:
        raise ValueError(f'invalid command: {cmd!r}')
    pos, door, weapon, enemy, pickup, hp = state
    pos_t = step_pos(pos, door, hp, cmd)
    door_t = step_door(door, pos_t, hp, cmd)
    weapon_t = step_weapon(weapon, pos_t, hp, cmd)
    enemy_t = step_enemy(enemy, pos_t, door_t, weapon_t)
    pickup_t = step_pickup(pickup, pos_t, hp)
    hp_t = step_hp(hp, pos_t, enemy_t, pickup_t)
    return (pos_t, door_t, weapon_t, enemy_t, pickup_t, hp_t)


def run(commands, initial=INITIAL_STATE):
    state = initial
    for c in commands:
        state = step(state, c)
    return state
