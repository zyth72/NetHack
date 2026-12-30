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

/* Picking up the merchandise must create the bill through the same
   path as in a generated shop. */
static void
make_shop(boolean potions)
{
    struct monst *shk;
    struct eshk *shop;
    struct obj *goods;
    coordxy x, y;

    make_room(FALSE);
    for (x = CX - 5; x <= CX + 15; ++x)
        for (y = CY - 3; y <= CY + 3; ++y)
            levl[x][y].roomno = ROOMOFFSET;
    svl.level.flags.has_shop = 1;
    svr.rooms[0].rtype = potions ? POTIONSHOP : WANDSHOP;
    shk = makemon(&mons[PM_SHOPKEEPER], CX - 5, CY, MM_ESHK | MM_NOMSG);
    if (!shk)
        agent_fatal("fixture_shopkeeper_failed");
    svr.rooms[0].resident = shk;
    shk->isshk = shk->mpeaceful = 1;
    shk->msleeping = 0;
    shop = ESHK(shk);
    shop->shoproom = ROOMOFFSET;
    shop->shoptype = svr.rooms[0].rtype;
    shop->shoplevel = u.uz;
    shop->shk.x = shk->mx;
    shop->shk.y = shk->my;
    shop->shd.x = CX - 6;
    shop->shd.y = CY;
    Strcpy(shop->shknam, "Ilya");
    check_special_room(FALSE);
    /* Water is always clear, so drinking one cannot release a random
       occupant from a milky or smoky bottle during the billing test. */
    goods = mksobj(potions ? POT_WATER : WAN_SLEEP, FALSE, FALSE);
    if (potions) {
        goods->quan = 2;
        goods->owt = weight(goods);
    } else {
        goods->spe = 3;
    }
    place_object(goods, CX, CY);
    docrt();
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
    } else if (!strcmp(name, "shop") || !strcmp(name, "potion_shop")) {
        make_shop(!strcmp(name, "potion_shop"));
    } else if (!strcmp(name, "backfire")) {
        make_room(FALSE);
        curse(give(WAN_SLEEP, 1));
        /* First rn2(WAND_BACKFIRE_CHANCE) rolls zero. Keep the original
           damage, object consumption and turn accounting in dozap(). */
        init_isaac64(167UL, rn2);
    } else if (!strcmp(name, "empty_wand")) {
        make_room(FALSE);
        give(WAN_SLEEP, 0);
        /* No exceptional last charge on this attempt. */
        init_isaac64(1UL, rn2);
    } else if (!strcmp(name, "probing")) {
        int i;

        make_room(FALSE);
        for (i = 1; i <= 2; ++i) {
            struct monst *mon = makemon(&mons[i == 1 ? PM_JACKAL : PM_NEWT],
                                        CX + i, CY, MM_NOMSG | MM_NOGRP);
            if (!mon)
                agent_fatal("fixture_monster_failed");
            mon->mpeaceful = mon->mcanmove = mon->msleeping = 0;
            mon->mfrozen = 100;
            mon->minvis = mon->perminvis = (i == 1);
        }
        give(WAN_PROBING, 3);
        docrt();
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
    struct monst *shk = *u.ushops ? shop_keeper(*u.ushops) : NULL;
    json_t *wands = json_array();

    for (obj = gi.invent; obj; obj = obj->nobj)
        if (obj->oclass == WAND_CLASS)
            json_array_append_new(wands, json_pack("{s:I,s:s,s:i}",
                "item_id", (json_int_t) obj->o_id, "type",
                OBJ_NAME(objects[obj->otyp]), "charges", (int) obj->spe));
    return json_pack("{s:o,s:I}", "wands", wands, "usage_debt",
                     (json_int_t) (shk ? ESHK(shk)->debit : 0L));
}
#endif
