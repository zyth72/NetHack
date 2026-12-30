/* Interface between the game core and the headless port. */
#ifndef NH_AGENT_H
#define NH_AGENT_H
void agent_command(int (*[][N_MOVEMODES])(void));
void agent_end_command(void);
boolean agent_direction(const char *);
int agent_position(coord *, const char *);
boolean agent_spell(int *, int);
const char *agent_spell_details(int, int *, char *);
struct obj *agent_object(const char *, int (*)(OBJ_P), boolean, long *);
void agent_saved(void);
void agent_finished(int);
void agent_wish(const char *, char *);
void agent_menu_object(winid, struct obj *);
void agent_menu_bill(winid, struct obj *, long, boolean);
void agent_finances(long, long);
void agent_shop_account(const char *, long, long, boolean);
void agent_monster_report(const struct monst *, const char *, const char *,
                          const char *, int);
char agent_crystal_target(void);
int agent_terrain_glyph(coordxy, coordxy, boolean);
#endif
