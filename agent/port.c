/* Typed callbacks for libnh's shim. Only decision windows have input.
 * Native menu identifiers, often pointers, never leave this process. */
#include "bridge.h"

extern struct window_procs shim_procs;

struct choice {
    anything id;
    unsigned flags;
};

struct window {
    int type;
    struct choice *entries;
    json_t *options, *prompt;
};
static struct window windows[64];

static void
init_port(int *argc UNUSED, char **argv UNUSED)
{
    iflags.window_inited = TRUE;
}

static void
bad_name(void)
{
    agent_fatal("invalid_character_name");
}

static int
no_keyboard(void)
{
    agent_fatal("unexpected_keyboard_input");
}

static int
no_pointer(coordxy *x UNUSED, coordxy *y UNUSED, int *mod UNUSED)
{
    agent_fatal("unexpected_pointer_input");
}

static void
diagnostic(const char *s)
{
    if (s && *s)
        fprintf(stderr, "%s\n", s);
}

static winid
create_window(int type)
{
    winid w;
    for (w = 1; w < (int) SIZE(windows); ++w)
        if (!windows[w].type) {
            windows[w].type = type;
            return w;
        }
    agent_fatal("too_many_windows");
}

static void
destroy_window(winid w)
{
    struct window *win = &windows[w];
    free(win->entries);
    json_decref(win->options);
    json_decref(win->prompt);
    memset(win, 0, sizeof *win);
}

static void
output(winid w, int attr UNUSED, const char *text)
{
    if (w > 0 && w < (int) SIZE(windows) && windows[w].type != NHW_STATUS
        && windows[w].type != NHW_MAP)
        agent_message(text);
}

static void
menu_start(winid w, unsigned long behavior UNUSED)
{
    int type = windows[w].type;
    destroy_window(w);
    windows[w].type = type;
    windows[w].options = json_array();
}

static void
menu_add(winid w, const glyph_info *glyph UNUSED, const anything *id,
         char accel UNUSED, char group UNUSED, int attr UNUSED, int color UNUSED,
         const char *label, unsigned flags_in)
{
    struct window *win = &windows[w];
    size_t n;
    json_t *option;
    struct obj *obj;

    if (!id || !id->a_void) {
        agent_message(label);
        return;
    }
    n = json_array_size(win->options);
    win->entries = realloc(win->entries, (n + 1) * sizeof *win->entries);
    if (!win->entries)
        agent_fatal("out_of_memory");
    win->entries[n].id = *id;
    win->entries[n].flags = flags_in;
    option = json_pack("{s:i,s:s}", "option_id", (int) n + 1,
                       "label", label ? label : "");
    if (flags_in & MENU_ITEMFLAGS_SELECTED)
        put(option, "selected", json_true());
    for (obj = gi.invent; obj; obj = obj->nobj)
        if (obj == id->a_obj) {
            put(option, "item_id", json_integer(obj->o_id));
            put(option, "quantity", json_integer(obj->quan));
            break;
        }
    json_array_append_new(win->options, option);
}

static void
menu_end(winid w, const char *prompt)
{
    json_decref(windows[w].prompt);
    windows[w].prompt = json_string(prompt ? prompt : "");
}

/* Only query_objlist knows that this menu entry represents an object.
   Don't dereference arbitrary menu identifiers as object pointers. */
void
agent_menu_object(winid w, struct obj *obj)
{
    json_t *options = windows[w].options;
    json_t *entry = json_array_get(options, json_array_size(options) - 1);
    if (entry) {
        put(entry, "quantity", json_integer(obj->quan));
        put(entry, "class", json_string(agent_item_class(obj->oclass)));
    }
}

/* Payment menu identifiers are bill indices, not object pointers. Each
   row must be paid in full, even if it represents a whole stack. */
void
agent_menu_bill(winid w, struct obj *obj, long price, boolean used_up)
{
    json_t *options = windows[w].options;
    json_t *entry = json_array_get(options, json_array_size(options) - 1);
    if (entry) {
        put(entry, "price", json_integer(price));
        put(entry, "used_up", json_boolean(used_up));
        if (!used_up && obj->where == OBJ_INVENT)
            put(entry, "item_id", json_integer(obj->o_id));
    }
}

static int
menu_select(winid w, int how, menu_item **items)
{
    struct window *win = &windows[w];
    json_t *reply, *selection, *entry;
    size_t i, n;

    *items = NULL;
    if (how == PICK_NONE || !json_array_size(win->options)) {
        json_array_foreach(win->options, i, entry)
            agent_message(agent_string(entry, "label"));
        return 0;
    }
    reply = agent_ask(json_pack("{s:s,s:b,s:O,s:O}", "kind", "menu",
                               "multiple", how == PICK_ANY, "prompt",
                               win->prompt, "options", win->options));
    if (!reply)
        return -1;
    selection = field(reply, "selections");
    n = json_array_size(selection);
    if (n > json_array_size(win->options) || (how == PICK_ONE && n > 1))
        agent_fatal("invalid_menu_selection");
    if (n)
        *items = (menu_item *) alloc(n * sizeof **items);
    json_array_foreach(selection, i, entry) {
        size_t idx = number(entry, "option_id") - 1;
        if (idx >= json_array_size(win->options))
            agent_fatal("invalid_menu_option");
        (*items)[i].item = win->entries[idx].id;
        (*items)[i].itemflags = win->entries[idx].flags;
        (*items)[i].count = field(entry, "count") ? number(entry, "count") : -1;
    }
    json_decref(reply);
    return (int) n;
}

static const char *
choice_name(char c)
{
    switch (c) {
    case 'y': return "yes";
    case 'n': return "no";
    case 'q': return "quit_prompt";
    case 'a': return "all";
    case 'r': return "right";
    case 'l': return "left";
    case 'h': return "hide";
    case 's': return "spin_web";
    case 'm': return "menu";
    case '#': return "amount";
    default: return NULL;
    }
}

static char
ask_choice(const char *query, const char *choices, char def)
{
    json_t *options, *pending, *reply;
    const char *p, *name;
    char result;

    /* Cancel maps to a negative answer even if the default is yes. */
    if (!choices || !*choices) {
        agent_unsupported_prompt(query);
        return '\033';
    }
    /* Newer done2() treats 'q' as quitting without the end-of-game
       display. Only an explicit yes may abandon the game over MCP.
       Keep 'q' as the cancellation path for ordinary multi-item prompts. */
    if (!strcmp(choices, ynqchars) && !strcmp(agent_current_action(), "quit"))
        choices = ynchars;
    result = strchr(choices, 'q') ? 'q' : strchr(choices, 'n') ? 'n' : '\0';
    options = json_array();
    for (p = choices; *p && *p != '\033'; ++p)
        if ((name = choice_name(*p)) != NULL)
            json_array_append_new(options, json_string(name));
    if (!json_array_size(options)) {
        json_decref(options);
        agent_unsupported_prompt(query);
        return result;
    }
    pending = json_pack("{s:s,s:s,s:o}", "kind", "choice", "prompt",
                        query, "options", options);
    if (choice_name(def))
        put(pending, "default", json_string(choice_name(def)));
    reply = agent_ask(pending);
    if (reply) {
        for (p = choices; *p; ++p)
            if ((name = choice_name(*p)) != NULL
                && !strcmp(name, agent_string(reply, "choice"))) {
                result = *p;
                if (*p == '#')
                    yn_number = number(reply, "count");
                break;
            }
        json_decref(reply);
    }
    return result;
}

/* Crystal balls take a map symbol in the original engine. Present the
   underlying categories and resolve that symbol locally, taking account
   of the same precedence rules as use_crystal_ball(). */
char
agent_crystal_target(void)
{
    int i;
    char ch, result = '\033';
    const char *label;
    json_t *classes = json_object(), *options = json_array(), *reply, *value;

    put(classes, "dungeon features", json_integer(defsyms[S_altar].sym));
    put(classes, "traps", json_integer('^'));
    for (i = ILLOBJ_CLASS + 1; i < MAXOCLASSES; ++i) {
        ch = def_oc_syms[i].sym;
        if (ch && def_char_is_furniture(ch) < 0
            && def_char_to_objclass(ch) == i)
            put(classes, def_oc_syms[i].name, json_integer(ch));
    }
    for (i = 1; i < MAXMCLASSES; ++i) {
        ch = def_monsyms[i].sym;
        if (ch && def_char_is_furniture(ch) < 0
            && def_char_to_objclass(ch) == MAXOCLASSES
            && def_char_to_monclass(ch) == i)
            put(classes, def_monsyms[i].explain, json_integer(ch));
    }
    json_object_foreach(classes, label, value)
        json_array_append_new(options, json_string(label));
    reply = agent_ask(json_pack("{s:s,s:s,s:o}", "kind", "choice",
                     "prompt", "What do you look for?", "options", options));
    if (reply) {
        result = (char) number(classes, agent_string(reply, "choice"));
        json_decref(reply);
    }
    json_decref(classes);
    return result;
}

static void
ask_text(const char *kind, const char *query, char *buf)
{
    json_t *reply = agent_ask(json_pack("{s:s,s:s,s:i}", "kind", kind,
                          "prompt", query, "max_length", BUFSZ - 1));
    if (reply) {
        copynchars(buf, agent_string(reply, "text"), BUFSZ - 1);
        json_decref(reply);
    } else {
        Strcpy(buf, "\033");
    }
}

static void
line_input(const char *query, char *buf)
{
    ask_text("text", query, buf);
}

void
agent_wish(const char *query, char *buf)
{
    ask_text("wish", query, buf);
}

void
agent_init_port(void)
{
    shim_procs.win_init_nhwindows = init_port;
    shim_procs.win_askname = bad_name;
    shim_procs.win_player_selection = agent_select_player;
    shim_procs.win_create_nhwindow = create_window;
    shim_procs.win_destroy_nhwindow = destroy_window;
    shim_procs.win_putstr = output;
    shim_procs.win_raw_print = shim_procs.win_raw_print_bold = diagnostic;
    shim_procs.win_start_menu = menu_start;
    shim_procs.win_add_menu = menu_add;
    shim_procs.win_end_menu = menu_end;
    shim_procs.win_select_menu = menu_select;
    shim_procs.win_yn_function = ask_choice;
    shim_procs.win_getlin = line_input;
    shim_procs.win_nhgetch = shim_procs.win_get_ext_cmd = no_keyboard;
    shim_procs.win_nh_poskey = no_pointer;
}
