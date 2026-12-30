"""The public action vocabulary. Used by tools/list, act and list_actions."""

from dataclasses import dataclass


@dataclass(frozen=True)
class Action:
    group: str
    description: str
    params: str = ""
    tool: bool = False

    @property
    def required(self):
        return [p for p in self.params.split() if not p.endswith("?")]

    @property
    def fields(self):
        return [p.rstrip("?") for p in self.params.split()]


ACTIONS = {
    "move": Action("explore", "Walk one step. Can attack an occupant. Set cautious to avoid attacking and automatic pickup.", "direction cautious?", True),
    "travel": Action("explore", "Follow a route to a known coordinate until arrival or interruption.", "target", True),
    "run": Action("explore", "Run in a direction until interrupted.", "direction"),
    "rush": Action("explore", "Rush in a direction until something interesting appears.", "direction"),
    "retravel": Action("explore", "Resume interrupted travel."),
    "search": Action("explore", "Search nearby cells for hidden doors or traps. Repetition can be interrupted.", "turns? force?", True),
    "wait": Action("explore", "Rest in place. Repetition can be interrupted by threats.", "turns? force?", True),
    "up": Action("explore", "Ascend from here. Leaving the dungeon may end the game.", tool=True),
    "down": Action("explore", "Descend from here.", tool=True),
    "jump": Action("explore", "Jump to a coordinate if able.", "target"),
    "teleport": Action("explore", "Attempt teleportation. A target only applies with control.", "target?"),
    "attack": Action("combat", "Force a melee attack in a direction, even at an unseen target.", "direction", True),
    "kick": Action("combat", "Kick a creature, door, or object.", "direction", True),
    "throw": Action("combat", "Throw the specified inventory item.", "item_id direction", True),
    "fire": Action("combat", "Fire from the quiver. May request ammunition.", "direction", True),
    "cast": Action("combat", "Cast a known spell using its spell_id. Supply direction or target when applicable.", "spell_id direction? target?", True),
    "pickup": Action("items", "Pick up from here. For multiple items answer the selection request.", tool=True),
    "drop": Action("items", "Drop an inventory stack or a specified count from it.", "item_id count?", True),
    "droptype": Action("items", "Select several stacks to drop."),
    "eat": Action("items", "Eat the specified carried item. Omit item_id to consider food on the ground.", "item_id?", True),
    "quaff": Action("items", "Drink a potion by item_id, or omit to consider a fountain or sink.", "item_id?", True),
    "read": Action("items", "Read an inventory item. Effects may request additional choices.", "item_id", True),
    "apply": Action("items", "Use a tool or other applicable item. Direction is used only if requested. Stethoscope readings appear in monster_reports.", "item_id direction? target?", True),
    "zap": Action("items", "Zap exactly this wand. Omit direction for an undirected effect or to choose later. Cancelling can cost a charge. Probing can return monster_reports.", "item_id direction?", True),
    "dip": Action("items", "Dip an item into a potion or feature. Choose the medium on request.", "item_id?"),
    "rub": Action("items", "Rub a lamp or stone.", "item_id"),
    "tip": Action("items", "Empty a container. Omit item_id to consider floor containers.", "item_id?"),
    "invoke": Action("items", "Invoke an item's special power.", "item_id direction? target?"),
    "autopickup": Action("items", "Toggle automatic pickup."),
    "wield": Action("equipment", "Wield a stack or part of it. Omit item_id to choose an item or bare hands.", "item_id? count?", True),
    "wear": Action("equipment", "Wear armor.", "item_id", True),
    "takeoff": Action("equipment", "Take off a worn piece of armor.", "item_id", True),
    "puton": Action("equipment", "Put on an accessory such as a ring.", "item_id"),
    "remove": Action("equipment", "Remove a worn accessory.", "item_id"),
    "quiver": Action("equipment", "Ready ammunition. Omit item_id to choose or clear.", "item_id? count?"),
    "swap": Action("equipment", "Swap primary and secondary weapons."),
    "twoweapon": Action("equipment", "Toggle two-weapon fighting."),
    "takeoffall": Action("equipment", "Select equipment to remove."),
    "open": Action("interact", "Try to open a door in the chosen direction.", "direction", True),
    "close": Action("interact", "Close a door.", "direction", True),
    "chat": Action("interact", "Talk to a neighboring creature.", "direction", True),
    "loot": Action("interact", "Loot a container here or interact with an adjacent creature.", "direction?", True),
    "untrap": Action("interact", "Check or disarm a trap in a direction, including here.", "direction", True),
    "force": Action("interact", "Force a container lock."),
    "ride": Action("interact", "Mount in a direction or dismount.", "direction?"),
    "pay": Action("interact", "Pay a shopkeeper. Usage fees can be collected before the menu. Choose whole rows by option_id using price, used_up and item_id when present.", "target?"),
    "sit": Action("interact", "Sit down here."),
    "wipe": Action("interact", "Wipe your face."),
    "engrave": Action("interact", "Write on the floor. Omit item_id to choose a tool or fingers.", "item_id?"),
    "pray": Action("abilities", "Pray for divine help. May be dangerous and takes several turns.", tool=True),
    "offer": Action("abilities", "Offer a sacrifice at an altar. Omit item_id to consider the ground.", "item_id?", True),
    "turn": Action("abilities", "Try to turn undead."),
    "enhance": Action("abilities", "Review or advance skills."),
    "monster": Action("abilities", "Use a special ability of your current form.", "direction? target?"),
    "look": Action("knowledge", "Examine the current square using the game's senses.", tool=True),
    "showtrap": Action("knowledge", "Examine an already discovered trap.", "direction"),
    "attributes": Action("knowledge", "Review your character's attributes."),
    "conduct": Action("knowledge", "Check voluntary challenges."),
    "chronicle": Action("knowledge", "Review major events."),
    "known": Action("knowledge", "List discovered object types."),
    "overview": Action("knowledge", "Review remembered dungeon levels."),
    "showgold": Action("knowledge", "Read finances: wallet, known_stashed and shop accounts with debt and credit. Costs no time."),
    "vanquished": Action("knowledge", "Review defeated creatures."),
    "genocided": Action("knowledge", "Review extinct or genocided species."),
    "annotate": Action("knowledge", "Name the current level."),
    "name": Action("knowledge", "Choose what to name and answer the following prompts."),
    "quit": Action("game", "End the game without saving. Requires confirmation.", tool=True),
}

GROUPS = sorted({a.group for a in ACTIONS.values()})
