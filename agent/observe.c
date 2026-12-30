/* Player knowledge only. In particular, no level typ, fmon, fobj, ftrap,
 * unexplored cells, object type numbers, or monster IDs cross this boundary. */
#include "bridge.h"

extern const char *const enc_stat[];

const char *
agent_item_class(int cls)
{
    switch (cls) {
    case WEAPON_CLASS: return "weapon";
    case ARMOR_CLASS: return "armor";
    case RING_CLASS: return "ring";
    case AMULET_CLASS: return "amulet";
    case TOOL_CLASS: return "tool";
    case FOOD_CLASS: return "food";
    case POTION_CLASS: return "potion";
    case SCROLL_CLASS: return "scroll";
    case SPBOOK_CLASS: return "spellbook";
    case WAND_CLASS: return "wand";
    case COIN_CLASS: return "coin";
    case GEM_CLASS: return "gem_or_rock";
    case ROCK_CLASS: return "boulder_or_statue";
    case BALL_CLASS: return "iron_ball";
    case CHAIN_CLASS: return "chain";
    case VENOM_CLASS: return "venom";
    default: return "object";
    }
}

json_t *
agent_inventory_item(struct obj *obj)
{
    json_t *item = json_pack("{s:I,s:s,s:s,s:I}",
                             "item_id", (json_int_t) obj->o_id,
                             "name", doname(obj), "class", agent_item_class(obj->oclass),
                             "quantity", (json_int_t) obj->quan);

    /* Looking at inventory is a normal observation: doname records visible
       appearances, but never grants knowledge of an unidentified type. */
    if (obj->dknown && objects[obj->otyp].oc_name_known
        && (obj->known || (obj->otyp != FAKE_AMULET_OF_YENDOR
                           && obj->otyp != AMULET_OF_YENDOR)))
        put(item, "type", json_string(OBJ_NAME(objects[obj->otyp])));
    if (obj->bknown && obj->oclass != COIN_CLASS)
        put(item, "beatitude", json_string(obj->cursed ? "cursed"
            : obj->blessed ? "blessed" : "uncursed"));
    if (obj->oclass == WAND_CLASS && obj->known)
        put(item, "charges", json_integer(obj->spe));
    if (obj->unpaid)
        put(item, "unpaid", json_true());
    if (!iflags.suppress_price && !program_state.restoring && is_unpaid(obj))
        put(item, "unpaid_price", json_integer(unpaid_cost(obj, COST_CONTENTS)));
    if (is_worn(obj))
        put(item, "equipped", json_string(obj == uwep ? "wielded"
            : obj == uswapwep ? "alternate" : obj == uquiver ? "quiver"
            : obj == uleft ? "left_ring" : obj == uright ? "right_ring" : "worn"));
    return item;
}

static json_t *
player_status(void)
{
    static const char *const hunger[] = {
        "satiated", "normal", "hungry", "weak", "fainting", "fainted", "starved"
    };
    int cap = near_capacity();
    json_t *conditions = json_array();
    json_t *player = json_pack(
        "{s:s,s:s,s:s,s:s,s:s,s:[i,i],s:i,s:i,s:i,s:i,s:i,s:i,s:I,s:s,s:s,s:b}",
        "name", svp.plname, "role", gu.urole.name.m, "race", gu.urace.noun,
        "gender", genders[flags.female].adj, "alignment", align_str(u.ualign.type),
        "position", (int) u.ux, (int) u.uy,
        "hp", Upolyd ? u.mh : u.uhp, "max_hp", Upolyd ? u.mhmax : u.uhpmax,
        "energy", u.uen, "max_energy", u.uenmax, "armor_class", u.uac,
        "experience_level", u.ulevel, "experience", (json_int_t) u.uexp,
        "hunger", hunger[u.uhs], "encumbrance", cap ? enc_stat[cap] : "normal",
        "autopickup", flags.pickup);

    if (Upolyd)
        put(player, "form", json_string(pmname(gy.youmonst.data, Ugender)));
    put(player, "attributes", json_pack(
        "{s:s,s:i,s:i,s:i,s:i,s:i}", "strength", get_strength_str(),
        "dexterity", ACURR(A_DEX), "constitution", ACURR(A_CON),
        "intelligence", ACURR(A_INT), "wisdom", ACURR(A_WIS),
        "charisma", ACURR(A_CHA)));
#define CONDITION(test, text) \
    if (test) json_array_append_new(conditions, json_string(text))
    CONDITION(Blind, "blind");
    CONDITION(Deaf, "deaf");
    CONDITION(Confusion, "confused");
    CONDITION(Stunned, "stunned");
    CONDITION(Hallucination, "hallucinating");
    CONDITION(Stoned, "petrifying");
    CONDITION(Slimed, "sliming");
    CONDITION(Strangled, "strangled");
    CONDITION(Sick, "sick");
    CONDITION(Vomiting, "vomiting");
    CONDITION(Glib, "slippery_hands");
    CONDITION(Wounded_legs, "wounded_legs");
    CONDITION(Underwater, "underwater");
    CONDITION(Levitation, "levitating");
    CONDITION(Flying, "flying");
    CONDITION(u.usteed, "riding");
    CONDITION(u.uswallow, "swallowed");
    CONDITION(u.utrap, "trapped");
    CONDITION(u.twoweap, "two_weapon");
#undef CONDITION
    put(player, "conditions", conditions);
    return player;
}

static json_t *
monster_at_glyph(int glyph, coordxy x, coordxy y, boolean *visible)
{
    int num = glyph_to_mon(glyph);
    struct monst *mon = m_at(x, y);
    const char *attitude = "unknown";
    const char *activity = NULL;
    unsigned how = 0;
    json_t *record;

    *visible = cansee(x, y) && !glyph_is_detected_monster(glyph);
    /* Restrict extra attributes to those available through far-look.
       A disguised mimic or hallucination must keep its displayed identity. */
    if (mon && !Hallucination && mon->data == &mons[num]
        && canspotmon(mon)) {
        *visible = canseemon(mon);
        how = howmonseen(mon);
        attitude = mon->mtame ? "tame" : mon->mpeaceful ? "peaceful" : "hostile";
        if (mon->mfrozen)
            activity = "immobile";
        else if (mon->msleeping)
            activity = "asleep";
        else if (mon->mstrategy & STRAT_WAITMASK)
            activity = "meditating";
    }
    record = json_pack("{s:[i,i],s:s,s:s}", "position", x, y,
                       "name", pmname(&mons[num], NEUTRAL), "attitude", attitude);
    if (activity)
        put(record, "activity", json_string(activity));
    if (how && how != MONSEEN_NORMAL) {
        json_t *senses = json_array();
#define SENSE(mask, text) \
        if (how & (mask)) json_array_append_new(senses, json_string(text))
        SENSE(MONSEEN_NORMAL, "vision");
        SENSE(MONSEEN_SEEINVIS, "see_invisible");
        SENSE(MONSEEN_INFRAVIS, "infravision");
        SENSE(MONSEEN_TELEPAT, "telepathy");
        SENSE(MONSEEN_XRAYVIS, "astral_vision");
        SENSE(MONSEEN_DETECT, "monster_detection");
        SENSE(MONSEEN_WARNMON, "warning");
#undef SENSE
        put(record, "perceived_by", senses);
    }
    return record;
}

static const char *
feature_name(int symbol)
{
    return is_cmap_room(symbol) ? "floor"
           : is_cmap_corr(symbol) ? "corridor"
           : is_cmap_wall(symbol) ? "wall"
           : is_cmap_trap(symbol) && Hallucination ? "trap"
           : defsyms[symbol].explanation;
}

/* Items can cover known traps and stair directions. Use #terrain for the
 * current field of view. Elsewhere, only consult the remembered surface,
 * excluding types that may encode hidden features. */
static void
add_background(json_t *cell, coordxy x, coordxy y)
{
    const char *surface;
    int symbol, background = agent_terrain_glyph(x, y, TRUE);

    if (glyph_is_trap(background)) {
        put(cell, "trap", json_string(feature_name(glyph_to_cmap(background))));
        background = agent_terrain_glyph(x, y, FALSE);
    }
    if (glyph_is_cmap(background)
        && (symbol = glyph_to_cmap(background)) > S_stone
        && symbol < MAXPCHARS && !is_cmap_trap(symbol)) {
        surface = feature_name(symbol);
    } else {
        switch (svl.lastseentyp[x][y]) {
        case ROOM: surface = "floor"; break;
        case CORR: surface = "corridor"; break;
        case STAIRS: surface = "stairs"; break;
        case LADDER: surface = "ladder"; break;
        case ALTAR: surface = "altar"; break;
        case FOUNTAIN: surface = "fountain"; break;
        case SINK: surface = "sink"; break;
        case ICE: surface = "ice"; break;
        default: return;
        }
    }
    put(cell, "terrain", json_string(surface));
}

/* The semantic glyph is the player's observation, independent of symbol
 * sets, color, terminal rendering, and the actual terrain behind secrets.
 * For an obscured square use only the hero's remembered glyph. */
static json_t *
map_cell(int glyph, coordxy x, coordxy y, boolean temporary)
{
    const char *key, *value;
    json_t *cell;
    int symbol;

    if (glyph_is_cmap(glyph)) {
        symbol = glyph_to_cmap(glyph);
        if (symbol <= S_stone || symbol >= MAXPCHARS)
            return NULL;
        key = is_cmap_trap(symbol) ? "trap" : "terrain";
        value = feature_name(symbol);
    } else if (glyph_is_object(glyph)) {
        key = "object";
        value = glyph_is_body(glyph) ? "corpse"
                : glyph_is_statue(glyph) ? "statue"
                : glyph_to_obj(glyph) == BOULDER ? "boulder"
                : agent_item_class(objects[glyph_to_obj(glyph)].oc_class);
    } else if (glyph_is_invisible(glyph)) {
        key = "marker";
        value = "unseen_creature";
    } else if (glyph_is_warning(glyph)) {
        key = "marker";
        value = "warning";
    } else {
        return NULL;
    }
    cell = json_pack("{s:[i,i],s:b,s:s}", "position", x, y,
                     "visible", !!cansee(x, y), key, value);
    if (glyph_is_warning(glyph))
        put(cell, "warning_level", json_integer(glyph_to_warning(glyph)));
    if (!temporary && (glyph_is_object(glyph) || glyph_is_trap(glyph)))
        add_background(cell, x, y);
    if (glyph_is_normal_piletop_obj(glyph) || glyph_is_piletop_generic_obj(glyph)
        || glyph_is_body_piletop(glyph) || glyph_is_fem_statue_piletop(glyph)
        || glyph_is_male_statue_piletop(glyph))
        put(cell, "pile", json_true());
    return cell;
}

json_t *
agent_map(boolean temporary)
{
    coordxy x, y;
    json_t *cells = json_array(), *visible = json_array(), *sensed = json_array();

    for (y = 0; y < ROWNO; ++y)
        for (x = 1; x < COLNO; ++x) {
            int glyph = glyph_at(x, y);
            json_t *cell;

            if (glyph_is_monster(glyph)) {
                if (!u_at(x, y)) {
                    boolean seen;
                    json_t *mon = monster_at_glyph(glyph, x, y, &seen);
                    json_array_append_new(seen ? visible : sensed, mon);
                }
                if (temporary)
                    continue;
                glyph = levl[x][y].glyph;
            }
            cell = map_cell(glyph, x, y, temporary);
            if (cell)
                json_array_append_new(cells, cell);
        }
    return json_pack("{s:I,s:{s:s,s:i},s:o,s:o,s:o}",
                     "turn", (json_int_t) svm.moves,
                     "level", "branch", svd.dungeons[u.uz.dnum].dname,
                     "depth", (int) depth(&u.uz),
                     "map", cells, "visible_monsters", visible,
                     "sensed_monsters", sensed);
}

json_t *
agent_state(void)
{
    int i, n = num_spells();
    struct obj *obj;
    json_t *state = agent_map(FALSE);
    json_t *inventory = json_array(), *spells = json_array();

    for (obj = gi.invent; obj; obj = obj->nobj)
        json_array_append_new(inventory, agent_inventory_item(obj));
    for (i = 0; i < n; ++i) {
        int fail;
        char retention[24];
        const char *category = agent_spell_details(i, &fail, retention);

        json_array_append_new(spells, json_pack("{s:i,s:s,s:i,s:b,s:s,s:i,s:s}",
            "spell_id", i + 1, "name", OBJ_NAME(objects[spellid(i)]),
            "level", svs.spl_book[i].sp_lev, "forgotten", !spellknow(i),
            "category", category, "failure_percent", fail, "retention", retention));
    }
    put(state, "player", player_status());
    put(state, "inventory", inventory);
    put(state, "spells", spells);
    return state;
}
