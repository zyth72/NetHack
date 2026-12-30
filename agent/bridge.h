/* Private to this port. No JSON types in the game core. */
#ifndef NH_AGENT_BRIDGE_H
#define NH_AGENT_BRIDGE_H
#include <jansson.h>
#include "hack.h"
#include "func_tab.h"
#include "agent.h"

#define field(json, key) json_object_get((json), (key))
#define number(json, key) json_integer_value(field(json, key))
#define put(json, key, val) json_object_set_new((json), (key), (val))

const char *agent_string(json_t *, const char *);
const char *agent_current_action(void);
void agent_init_port(void);
void agent_select_player(void);
void agent_message(const char *);
void agent_unsupported_prompt(const char *);
void agent_fatal(const char *) NORETURN;
json_t *agent_ask(json_t *);
json_t *agent_state(void);
json_t *agent_map(boolean);
const char *agent_item_class(int);
json_t *agent_inventory_item(struct obj *);
#ifdef NH_AGENT_TESTS
void agent_fixture(const char *);
json_t *agent_test_state(void);
#endif
#endif
