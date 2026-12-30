/* Blocking decision points in an otherwise normal NetHack process.
 * stdin and a private copy of stdout carry JSON lines to the MCP adapter.
 * The core keeps its actual call stack while the client decides. */
#include "bridge.h"

extern int nhmain(int, char **);
static FILE *replies;
static json_t *config, *command, *messages, *last_state, *detections, *finances;
static json_t *monster_reports;
static const char *failure;

const char *
agent_string(json_t *obj, const char *key)
{
    const char *s = json_string_value(field(obj, key));
    return s ? s : "";
}

const char *
agent_current_action(void)
{
    return agent_string(command, "action");
}

static void
send_json(json_t *packet)
{
    if (json_dumpf(packet, replies, JSON_COMPACT) < 0
        || fputc('\n', replies) == EOF || fflush(replies))
        exit(EXIT_FAILURE);
    json_decref(packet);
}

void
agent_fatal(const char *reason)
{
    send_json(json_pack("{s:s,s:s}", "status", "error", "error", reason));
    exit(EXIT_FAILURE);
}

static json_t *
read_json(void)
{
    char *line = NULL;
    size_t capacity = 0;
    json_t *packet;

    if (getline(&line, &capacity, stdin) < 0)
        exit(EXIT_SUCCESS);
    packet = json_loads(line, JSON_REJECT_DUPLICATES, NULL);
    free(line);
    if (!json_is_object(packet))
        agent_fatal("invalid_packet");
    return packet;
}

void
agent_message(const char *line)
{
    if (line && *line) {
        json_t *s = json_string(line);
        if (!s) {
            /* Older text data can contain single-byte characters. Retain
               the readable part instead of silently losing the message. */
            char *safe = dupstr(line), *p;
            for (p = safe; *p; ++p)
                if ((unsigned char) *p >= 0x80)
                    *p = '?';
            s = json_string(safe);
            free(safe);
        }
        json_array_append_new(messages, s);
    }
}

void
agent_unsupported_prompt(const char *prompt)
{
    failure = "unsupported_prompt";
    agent_message(prompt);
}

/* Only record amounts from #showgold. Avoid scanning undiscovered shops
   or containers while constructing a normal player observation. */
void
agent_finances(long wallet, long stashed)
{
    json_decref(finances);
    finances = json_pack("{s:I,s:I,s:[]}", "wallet", (json_int_t) wallet,
                         "known_stashed", (json_int_t) stashed, "accounts");
}

void
agent_shop_account(const char *name, long credit, long debt, boolean current)
{
    json_t *account = json_pack("{s:I,s:I,s:b}", "credit", (json_int_t) credit,
                                "debt", (json_int_t) debt, "current", current);
    if (name)
        put(account, "shopkeeper", json_string(name));
    json_array_append_new(field(finances, "accounts"), account);
}

/* Only mstatusline can publish these measurements. Use the exact displayed
   name, including hallucination, and never expose a hidden location, species
   or persistent identifier. A probing ray can reach several monsters. */
void
agent_monster_report(const struct monst *mon, const char *display_name,
                     const char *alignment, const char *size, int ac)
{
    json_t *conditions = json_array();
    json_t *entry = json_pack(
        "{s:I,s:s,s:s,s:s,s:i,s:i,s:i,s:i,s:s}",
        "turn", (json_int_t) svm.moves, "display_name", display_name,
        "alignment", alignment, "size", size, "level", mon->m_lev,
        "hp", mon->mhp, "max_hp", mon->mhpmax, "armor_class", ac,
        "attitude", Hallucination ? "unknown" : mon->mtame ? "tame"
                         : mon->mpeaceful ? "peaceful" : "hostile");

#define NOTE(test, text) \
    if (test) json_array_append_new(conditions, json_string(text))
    NOTE(mon->meating, "eating");
    NOTE(mon->mcan, "cancelled");
    NOTE(mon->mconf, "confused");
    NOTE(mon->mblinded || !mon->mcansee, "blind");
    NOTE(mon->mstun, "stunned");
    NOTE(mon->mflee, "scared");
    NOTE(mon->mtrapped, "trapped");
    NOTE(mon->minvis, "invisible");
    NOTE(mon->mleashed, "leashed");
    NOTE(mon->mspeed == MFAST, "fast");
    NOTE(mon->mspeed == MSLOW, "slow");
#undef NOTE
    put(entry, "conditions", conditions);
    if (mon->msleeping)
        put(entry, "activity", json_string("asleep"));
    else if (mon->mfrozen || !mon->mcanmove)
        put(entry, "activity", json_string("immobile"));
    else if (mon->mstrategy & STRAT_WAITMASK)
        put(entry, "activity", json_string("meditating"));
    if (!monster_reports)
        monster_reports = json_array();
    json_array_append_new(monster_reports, entry);
}

/* result owns pending and summary. Save and end callbacks run after
 * teardown has started, so must not touch the map or inventory there. */
static void
report(const char *status, json_t *pending, json_t *summary)
{
    json_t *result = json_pack("{s:s,s:o}", "status", status,
                               "messages", messages);
    messages = json_array();
    if (detections) {
        put(result, "detections", detections);
        detections = NULL;
    }
    if (finances) {
        put(result, "finances", finances);
        finances = NULL;
    }
    if (monster_reports) {
        put(result, "monster_reports", monster_reports);
        monster_reports = NULL;
    }
    if (failure) {
        put(result, "error", json_string(failure));
        failure = NULL;
    }
    if (pending)
        put(result, "pending", pending);
    if (summary) {
        put(result, "result", summary);
    } else {
        if (strcmp(status, "saved") && !program_state.gameover) {
            json_decref(last_state);
            last_state = agent_state();
        }
        json_object_set(result, "state", last_state);
    }
#ifdef NH_AGENT_TESTS
    if (!summary && strcmp(status, "saved"))
        put(result, "_test", agent_test_state());
#endif
    send_json(result);
}

/* The adapter validates request IDs and answer schemas before resuming
 * this particular frame. No answer is ever queued for a future prompt. */
json_t *
agent_ask(json_t *pending)
{
    json_t *reply;

    if (!last_state)
        agent_fatal("unexpected_startup_prompt");
    report("pending", pending, NULL);
    reply = read_json();
    if (json_is_true(field(reply, "cancel"))) {
        json_decref(reply);
        return NULL;
    }
    return reply;
}

void
agent_saved(void)
{
    report("saved", NULL, NULL);
}

void
agent_finished(int how)
{
    const char *outcome = (how == ASCENDED) ? "ascended"
                          : (how == QUIT) ? "quit"
                          : (how == ESCAPED) ? "escaped"
                          : (how < PANICKED) ? "died" : "aborted";
    report("ended", NULL, json_pack(
        "{s:s,s:s,s:s,s:I,s:I,s:I,s:i,s:i}",
        "outcome", outcome, "reason", svk.killer.name, "name", svp.plname,
        "turn", (json_int_t) svm.moves, "score", (json_int_t) u.urexp,
        "gold", (json_int_t) gd.done_money, "experience_level", (int) u.ulevel,
        "depth", (int) depth(&u.uz)));
}

void
agent_select_player(void)
{
    int role = str2role(agent_string(config, "role"));
    int race = str2race(agent_string(config, "race"));
    int gender = str2gend(agent_string(config, "gender"));
    int alignment = str2align(agent_string(config, "alignment"));
    int i;

    if (json_is_true(field(config, "restore")))
        agent_fatal("restore_failed");
    if (!validrole(role))
        agent_fatal("invalid_role");
    if (!field(config, "gender"))
        gender = ROLE_NONE;
    if (!field(config, "alignment"))
        alignment = ROLE_NONE;
    for (i = 0; races[i].noun; ++i) {
        if ((!field(config, "race") || race == i) && validrace(role, i)
            && (!field(config, "alignment") || validalign(role, i, alignment))
            && (!field(config, "gender") || validgend(role, i, gender)))
            break;
    }
    if (!races[i].noun)
        agent_fatal("invalid_character_combination");
    flags.initrole = role;
    flags.initrace = i;
    flags.initgend = (gender < 0) ? randgend(role, i) : gender;
    flags.female = flags.initgend;
    flags.initalign = (alignment < 0) ? randalign(role, i) : alignment;
}

static struct obj *
inventory_object(json_int_t id)
{
    struct obj *obj;

    for (obj = gi.invent; obj; obj = obj->nobj)
        if (id == obj->o_id)
            return obj;
    return NULL;
}

static boolean
vector(json_t *dir, int *dx, int *dy, int *dz)
{
    size_t i, n = json_array_size(dir);
    json_t *value;

    if (n != 2 && n != 3)
        return FALSE;
    json_array_foreach(dir, i, value)
        if (!json_is_integer(value) || json_integer_value(value) < -1
            || json_integer_value(value) > 1)
            return FALSE;
    *dx = json_integer_value(json_array_get(dir, 0));
    *dy = json_integer_value(json_array_get(dir, 1));
    *dz = n == 3 ? json_integer_value(json_array_get(dir, 2)) : 0;
    return n == 2 || (*dz && !*dx && !*dy);
}

static boolean
allowed(const char *action)
{
    static const char *const commands[] = {
#include "commands.inc"
    };
    size_t i;

    for (i = 0; i < SIZE(commands); ++i)
        if (!strcmp(action, commands[i]))
            return TRUE;
    return FALSE;
}

void
agent_end_command(void)
{
    json_decref(command);
    command = NULL;
}

/* Only queue native command functions. getobj/getdir/getpos consume their
 * own arguments lazily, even when intervening prompts have been answered. */
void
agent_command(int (*movement[][N_MOVEMODES])(void))
{
    const struct ext_func_tab *entry;
    const char *action;
    struct obj *obj;
    int dir, mode, dx, dy, dz;

    agent_end_command();
    flush_screen(1);
    flags.paranoia_bits |= PARANOID_REMOVE; /* never auto-select worn gear */
#ifdef NH_AGENT_TESTS
    if (!last_state)
        agent_fixture(agent_string(config, "fixture"));
#endif
    for (;;) {
        report("ready", NULL, NULL);
        agent_end_command();
        command = read_json();
        action = agent_current_action();
        if (!allowed(action)) {
            failure = "unsupported_action";
            continue;
        }
        if (field(command, "direction")
            && !vector(field(command, "direction"), &dx, &dy, &dz)) {
            failure = "invalid_direction";
            continue;
        }
        if (field(command, "item_id")) {
            obj = inventory_object(number(command, "item_id"));
            if (!obj) {
                failure = "item_not_in_inventory";
                continue;
            }
            if (number(command, "count") > obj->quan) {
                failure = "invalid_count";
                continue;
            }
        }
        gc.command_count = 0;
        gm.multi = 0;
        svc.context.move = TRUE;
        svc.context.travel = svc.context.travel1 = 0;
        if (!strcmp(action, "move") || !strcmp(action, "attack")
            || !strcmp(action, "run") || !strcmp(action, "rush")) {
            if (!vector(field(command, "direction"), &dx, &dy, &dz)
                || dz || (dir = xytodir(dx, dy)) == DIR_ERR) {
                failure = "invalid_direction";
                continue;
            }
            mode = !strcmp(action, "run") ? MV_RUN
                   : !strcmp(action, "rush") ? MV_RUSH : MV_WALK;
            if (!strcmp(action, "attack"))
                cmdq_add_ec(CQ_CANNED, do_fight);
            else if (json_is_true(field(command, "cautious")))
                cmdq_add_ec(CQ_CANNED, do_reqmenu);
            cmdq_add_ec(CQ_CANNED, movement[dir][mode]);
            json_object_del(command, "direction");
            return;
        }
        for (entry = extcmdlist; entry->ef_txt; ++entry)
            if (!strcmp(action, entry->ef_txt))
                break;
        if (!entry->ef_txt || (entry->flags & (WIZMODECMD | INTERNALCMD
                                | PREFIXCMD | CMD_NOT_AVAILABLE | MOVEMENTCMD))) {
            failure = "unsupported_action";
            continue;
        }
        if (entry->f_text && number(command, "turns") > 1) {
            gc.command_count = number(command, "turns");
            gm.multi = gc.command_count - 1;
        }
        /* Use NetHack's explicit inventory variant, so a fountain, corpse,
         * altar or box on the floor cannot take priority over an item ID. */
        if ((field(command, "item_id")
             && (!strcmp(action, "eat") || !strcmp(action, "offer")
                 || !strcmp(action, "quaff") || !strcmp(action, "tip")))
            || (!strcmp(action, "loot") && field(command, "direction"))
            || (json_is_true(field(command, "force"))
                && (!strcmp(action, "wait") || !strcmp(action, "search"))))
            cmdq_add_ec(CQ_CANNED, do_reqmenu);
        cmdq_add_ec(CQ_CANNED, entry->ef_funct);
        return;
    }
}

struct obj *
agent_object(const char *verb, int (*acceptable)(OBJ_P), boolean allow_count,
             long *count)
{
    struct obj *obj;
    json_t *choices, *reply;
    json_int_t id = number(command, "item_id");
    boolean hands = FALSE;

    if (id) {
        *count = number(command, "count");
        json_object_del(command, "item_id");
        json_object_del(command, "count");
    } else {
        choices = json_array();
        if (acceptable(NULL) >= GETOBJ_DOWNPLAY)
            json_array_append_new(choices, json_pack("{s:s}", "choice", "hands"));
        for (obj = gi.invent; obj; obj = obj->nobj)
            if (acceptable(obj) >= GETOBJ_DOWNPLAY)
                json_array_append_new(choices, agent_inventory_item(obj));
        if (!json_array_size(choices)) {
            json_decref(choices);
            You("have nothing to %s.", verb);
            return NULL;
        }
        reply = agent_ask(json_pack("{s:s,s:s,s:b,s:o}", "kind", "item",
                                    "prompt", verb, "allow_count", allow_count,
                                    "options", choices));
        if (!reply)
            return NULL;
        id = number(reply, "item_id");
        hands = !strcmp(agent_string(reply, "choice"), "hands");
        *count = number(reply, "count");
        json_decref(reply);
    }
    if (hands && acceptable(NULL) >= GETOBJ_DOWNPLAY)
        return &pseudoobj[pseudo_hands];
    obj = inventory_object(id);
    if (!obj)
        failure = "item_not_in_inventory";
    else if (acceptable(obj) < GETOBJ_DOWNPLAY)
        failure = "wrong_item_type";
    else if (*count && (!allow_count || *count < 1 || *count > obj->quan
                        || (!strcmp(verb, "throw") && *count > 1
                            && obj->oclass != COIN_CLASS)))
        failure = "invalid_count";
    else
        return obj;
    return NULL;
}

boolean
agent_direction(const char *prompt)
{
    json_t *reply = NULL, *dir = field(command, "direction");
    int dx, dy, dz;
    boolean valid;

    if (!dir) {
        reply = agent_ask(json_pack("{s:s,s:s}", "kind", "direction", "prompt",
                                    (prompt && *prompt != '^') ? prompt
                                                               : "Direction?"));
        if (!reply)
            return FALSE;
        dir = field(reply, "direction");
    }
    valid = vector(dir, &dx, &dy, &dz);
    json_decref(reply);
    json_object_del(command, "direction");
    if (valid)
        u.dx = dx, u.dy = dy, u.dz = dz;
    else
        failure = "invalid_direction";
    return valid;
}

int
agent_position(coord *cc, const char *goal)
{
    json_t *reply = NULL, *pos = field(command, "target");

    /* browse_map provides a temporary detection overlay for inspection.
       The engine ignores the cursor position in this case. */
    if (iflags.terrainmode) {
        json_t *overlay = agent_map(TRUE);
        put(overlay, "origin", json_pack("[i,i]", u.ux, u.uy));
        put(overlay, "subject", json_string(goal ? goal : "map"));
        if (!detections)
            detections = json_array();
        json_array_append_new(detections, overlay);
        return LOOK_QUICK;
    }
    if (!pos) {
        reply = agent_ask(json_pack("{s:s,s:s}", "kind", "target",
                                    "prompt", goal ? goal : "Target?"));
        if (!reply)
            return -1;
        pos = field(reply, "target");
    }
    cc->x = json_integer_value(json_array_get(pos, 0));
    cc->y = json_integer_value(json_array_get(pos, 1));
    json_decref(reply);
    json_object_del(command, "target");
    return isok(cc->x, cc->y) ? LOOK_TRADITIONAL : -1;
}

boolean
agent_spell(int *idx, int total)
{
    json_int_t slot = number(command, "spell_id");
    json_object_del(command, "spell_id");
    if (slot < 1 || slot > total) {
        failure = "invalid_spell_id";
        return FALSE;
    }
    *idx = (int) slot - 1;
    return TRUE;
}

int
main(int argc, char **argv)
{
    /* Even a diagnostic from a library writing to stdout should not
       become a protocol message. */
    replies = fdopen(dup(STDOUT_FILENO), "w");
    if (!replies || dup2(STDERR_FILENO, STDOUT_FILENO) < 0)
        return EXIT_FAILURE;
    if (argc == 2 && !strcmp(argv[1], "--commands")) {
        json_t *catalog = json_array();
        struct ext_func_tab *e;
        for (e = extcmdlist; e->ef_txt; ++e)
            json_array_append_new(catalog, json_pack("{s:s,s:i}",
                                  "name", e->ef_txt, "flags", (int) e->flags));
        send_json(catalog);
        return EXIT_SUCCESS;
    }
    messages = json_array();
    config = read_json();
    agent_init_port();
    return nhmain(argc, argv);
}
