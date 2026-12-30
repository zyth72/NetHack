/* Private, compile-time-only test scenarios. No production action can
 * enter these paths or read the diagnostic inventory. */
#ifdef NH_AGENT_TESTS
#include "bridge.h"

#define CX 35
#define CY 10

static void
make_room(boolean door)
{
    coordxy x, y;
    struct monst *mon, *next;
    struct trap *trap;

    /* makemon calls newsym. Shut off the random starting room's field of
       view before changing terrain, or it can remember a tile behind the
       new closed door before the replacement room has ever been seen. */
    vision_recalc(2);
    svl.level.flags.rndmongen = 0; /* this room contains only the test actors */
    for (mon = fmon; mon; mon = next) {
        next = mon->nmon;
        if (!DEADMONSTER(mon))
            mongone(mon);
    }
    for (x = CX - 6; x <= CX + 16; ++x)
        for (y = CY - 4; y <= CY + 4; ++y) {
            struct rm *loc = &levl[x][y];
            delallobj(x, y);
            del_engr_at(x, y);
            if ((trap = t_at(x, y)) != NULL)
                deltrap(trap);
            memset(loc, 0, sizeof *loc);
            svl.lastseentyp[x][y] = STONE;
            loc->glyph = cmap_to_glyph(S_stone);
            loc->lit = 1;
            loc->typ = (y == CY - 4 || y == CY + 4) ? HWALL
                       : (x == CX - 6 || x == CX + 16
                          || (door && x == CX + 1)) ? VWALL : ROOM;
        }
    u_on_newpos(CX, CY);
    if (door) {
        struct rm *loc = &levl[CX + 1][CY];
        loc->typ = DOOR;
        loc->doormask = D_CLOSED;
        levl[CX - 6][CY].typ = SDOOR;
        trap = maketrap(CX, CY - 1, PIT);
        if (!trap)
            agent_fatal("fixture_trap_failed");
        /* maketrap digs up buried treasure from the original level.
           A coin on top would hide the pit's glyph even after discovery. */
        delallobj(CX, CY - 1);
        trap->tseen = 0;
        mon = makemon(&mons[PM_JACKAL], CX + 2, CY, MM_NOMSG | MM_NOGRP);
        if (!mon)
            agent_fatal("fixture_monster_failed");
        mon->mpeaceful = mon->mcanmove = 0;
        mon->mfrozen = 100;
    }
    vision_reset();
    docrt();
}

static struct obj *
give(int type, int charges)
{
    struct obj *obj = mksobj(type, FALSE, FALSE);
    if (obj->oclass == WAND_CLASS)
        obj->spe = charges;
    return addinv(obj);
}

static void
ascension(void)
{
    d_level earth = earth_level, astral = astral_level;
    coordxy x, y;

    give(AMULET_OF_YENDOR, 0);
    goto_level(&earth, FALSE, FALSE, FALSE);
    goto_level(&astral, FALSE, FALSE, FALSE);
    for (x = 1; x < COLNO; ++x)
        for (y = 0; y < ROWNO; ++y) {
            struct rm *loc = &levl[x][y];
            if (IS_ALTAR(loc->typ) && (loc->altarmask & AM_SANCTUM)
                && (loc->altarmask & AM_MASK) == Align2amask(u.ualign.type)) {
                if (m_at(x, y))
                    mongone(m_at(x, y));
                u_on_newpos(x, y);
                docrt();
                return;
            }
        }
    agent_fatal("fixture_no_high_altar");
}

void
agent_fixture(const char *name)
{
    if (!*name)
        return;
    if (!strcmp(name, "ascension")) {
        ascension();
    } else if (!strcmp(name, "stairs")) {
        stairway *stairs = stairway_find_dir(FALSE);
        if (!stairs)
            agent_fatal("fixture_no_stairs");
        if (m_at(stairs->sx, stairs->sy))
            mongone(m_at(stairs->sx, stairs->sy));
        u_on_newpos(stairs->sx, stairs->sy);
        docrt();
    } else if (!strcmp(name, "danger")) {
        struct monst *mon;
        make_room(FALSE);
        mon = makemon(&mons[PM_JACKAL], CX + 1, CY, MM_NOMSG | MM_NOGRP);
        if (!mon)
            agent_fatal("fixture_monster_failed");
        mon->mpeaceful = mon->msleeping = 0;
        flags.safe_wait = 1;
        docrt();
    } else if (!strcmp(name, "mimic")) {
        struct monst *mon;
        make_room(FALSE);
        mon = makemon(&mons[PM_SMALL_MIMIC], CX + 1, CY,
                      MM_NOMSG | MM_NOGRP);
        if (!mon)
            agent_fatal("fixture_monster_failed");
        mon->m_ap_type = M_AP_OBJECT;
        mon->mappearance = CHEST;
        mon->mpeaceful = 0;
        recalc_block_point(CX + 1, CY);
        docrt();
    } else if (!strcmp(name, "burden")) {
        make_room(FALSE);
        give(BOULDER, 0);
    } else if (!strcmp(name, "door") || !strcmp(name, "sense")
               || !strcmp(name, "discovery") || !strcmp(name, "covered")
               || !strcmp(name, "invisible")
               || !strcmp(name, "warning")
               || !strcmp(name, "detect")
               || !strcmp(name, "hallucination")) {
        make_room(TRUE);
        if (!strcmp(name, "sense")) {
            HTelepat |= FROMOUTSIDE;
            make_blinded(100L, FALSE);
        } else if (!strcmp(name, "discovery") || !strcmp(name, "covered")) {
            if (!strcmp(name, "covered"))
                (void) mkgold(10L, CX, CY - 1);
            give(WAN_SECRET_DOOR_DETECTION, 2);
        } else if (!strcmp(name, "invisible")) {
            struct monst *mon = m_at(CX + 2, CY);
            mon->minvis = mon->perminvis = 1;
            give(WAN_SECRET_DOOR_DETECTION, 2);
        } else if (!strcmp(name, "warning")) {
            HWarning |= FROMOUTSIDE;
            m_at(CX + 2, CY)->m_lev = 16;
        } else if (!strcmp(name, "hallucination")) {
            (void) make_hallucinated(100L, FALSE, 0L);
        } else if (!strcmp(name, "detect")) {
            struct obj *ball = give(CRYSTAL_BALL, 0);
            ball->spe = 3;
            ball->blessed = 1;
            ABASE(A_INT) = AMAX(A_INT) = 18;
        }
        docrt();
    } else if (!strcmp(name, "items")) {
        make_room(FALSE);
        give(WAN_LIGHT, 5);
        give(WAN_WISHING, 2);
        give(WAN_SLEEP, 3);
        give(RIN_PROTECTION, 0);
    } else if (!strcmp(name, "tools")) {
        make_room(FALSE);
        give(OIL_LAMP, 0);
        give(CRYSTAL_BALL, 0)->spe = 0;
        give(SACK, 0);
    } else if (!strcmp(name, "room")) {
        make_room(FALSE);
    } else {
        agent_fatal("unknown_fixture");
    }
}

json_t *
agent_test_state(void)
{
    struct obj *obj;
    json_t *wands = json_array();

    for (obj = gi.invent; obj; obj = obj->nobj)
        if (obj->oclass == WAND_CLASS)
            json_array_append_new(wands, json_pack("{s:I,s:s,s:i}",
                "item_id", (json_int_t) obj->o_id, "type",
                OBJ_NAME(objects[obj->otyp]), "charges", (int) obj->spe));
    return json_pack("{s:o}", "wands", wands);
}
#endif
