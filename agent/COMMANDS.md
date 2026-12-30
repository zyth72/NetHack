# NetHack 操作清单

由 `python3 -m agent.catalog` 生成。修改 `agent/actions.py` 或命令表后请重新生成。

## 给模型的 67 个游戏动作

全部可通过 `act` 调用，30 个另有同名独立工具。参数尾部的 `?` 表示可省略。
游戏中随时可能出现确认。由引擎决定是否追问，用最新的 `request_id` 回答或取消。
下表表示已接入的入口。具体场景的验证范围见[测试记录](TESTING.md)。

开局、观察、存档、恢复及决策工具见[接口说明](README.md)。

### 移动与探索 `explore`

| 动作 | 含义 | 初始参数 | 常见后续请求 | 独立工具 |
| --- | --- | --- | --- | --- |
| `move` | Walk one step. Can attack an occupant. Set cautious to avoid attacking and automatic pickup. | direction cautious? | 攻击确认等 | 是 |
| `travel` | Follow a route to a known coordinate until arrival or interruption. | target | — | 是 |
| `run` | Run in a direction until interrupted. | direction | — | — |
| `rush` | Rush in a direction until something interesting appears. | direction | — | — |
| `retravel` | Resume interrupted travel. | — | — | — |
| `search` | Search nearby cells for hidden doors or traps. Repetition can be interrupted. | turns? force? | — | 是 |
| `wait` | Rest in place. Repetition can be interrupted by threats. | turns? force? | — | 是 |
| `up` | Ascend from here. Leaving the dungeon may end the game. | — | 离开地牢确认 | 是 |
| `down` | Descend from here. | — | — | 是 |
| `jump` | Jump to a coordinate if able. | target | — | — |
| `teleport` | Attempt teleportation. A target only applies with control. | target? | 位置或确认 | — |

### 战斗与施法 `combat`

| 动作 | 含义 | 初始参数 | 常见后续请求 | 独立工具 |
| --- | --- | --- | --- | --- |
| `attack` | Force a melee attack in a direction, even at an unseen target. | direction | — | 是 |
| `kick` | Kick a creature, door, or object. | direction | — | 是 |
| `throw` | Throw the specified inventory item. | item_id direction | 确认 | 是 |
| `fire` | Fire from the quiver. May request ammunition. | direction | 弹药选择 | 是 |
| `cast` | Cast a known spell using its spell_id. Supply direction or target when applicable. | spell_id direction? target? | 方向、坐标、对象或文本 | 是 |

### 物品与消耗品 `items`

| 动作 | 含义 | 初始参数 | 常见后续请求 | 独立工具 |
| --- | --- | --- | --- | --- |
| `pickup` | Pick up from here. For multiple items answer the selection request. | — | 地面物品与数量 | 是 |
| `drop` | Drop an inventory stack or a specified count from it. | item_id count? | — | 是 |
| `droptype` | Select several stacks to drop. | — | 类别与物品多选 | — |
| `eat` | Eat the specified carried item. Omit item_id to consider food on the ground. | item_id? | 地面食物确认或背包物品 | 是 |
| `quaff` | Drink a potion by item_id, or omit to consider a fountain or sink. | item_id? | 水源确认或背包物品 | 是 |
| `read` | Read an inventory item. Effects may request additional choices. | item_id | 确认、物品、坐标或文本 | 是 |
| `apply` | Use a tool or other applicable item. Direction is used only if requested. Stethoscope readings appear in monster_reports. | item_id direction? target? | 物品、方向、坐标、菜单或确认 | 是 |
| `zap` | Zap exactly this wand. Omit direction for an undirected effect or to choose later. Cancelling can cost a charge. Probing can return monster_reports. | item_id direction? | 方向、许愿等 | 是 |
| `dip` | Dip an item into a potion or feature. Choose the medium on request. | item_id? | 物品、浸泡介质 | — |
| `rub` | Rub a lamp or stone. | item_id | 物品或许愿 | — |
| `tip` | Empty a container. Omit item_id to consider floor containers. | item_id? | 容器、确认 | — |
| `invoke` | Invoke an item's special power. | item_id direction? target? | 随神器变化 | — |
| `autopickup` | Toggle automatic pickup. | — | — | — |

### 装备 `equipment`

| 动作 | 含义 | 初始参数 | 常见后续请求 | 独立工具 |
| --- | --- | --- | --- | --- |
| `wield` | Wield a stack or part of it. Omit item_id to choose an item or bare hands. | item_id? count? | 物品或空手 | 是 |
| `wear` | Wear armor. | item_id | — | 是 |
| `takeoff` | Take off a worn piece of armor. | item_id | — | 是 |
| `puton` | Put on an accessory such as a ring. | item_id | 左右手 | — |
| `remove` | Remove a worn accessory. | item_id | — | — |
| `quiver` | Ready ammunition. Omit item_id to choose or clear. | item_id? count? | 弹药或清空 | — |
| `swap` | Swap primary and secondary weapons. | — | — | — |
| `twoweapon` | Toggle two-weapon fighting. | — | — | — |
| `takeoffall` | Select equipment to remove. | — | 装备多选 | — |

### 与环境和生物交互 `interact`

| 动作 | 含义 | 初始参数 | 常见后续请求 | 独立工具 |
| --- | --- | --- | --- | --- |
| `open` | Try to open a door in the chosen direction. | direction | 开锁确认 | 是 |
| `close` | Close a door. | direction | — | 是 |
| `chat` | Talk to a neighboring creature. | direction | 对话选项、金额 | 是 |
| `loot` | Loot a container here or interact with an adjacent creature. | direction? | 方向、容器与物品多选 | 是 |
| `untrap` | Check or disarm a trap in a direction, including here. | direction | 确认 | 是 |
| `force` | Force a container lock. | — | 确认 | — |
| `ride` | Mount in a direction or dismount. | direction? | — | — |
| `pay` | Pay a shopkeeper. Usage fees can be collected before the menu. Choose whole rows by option_id using price, used_up and item_id when present. | target? | 坐标、账单或金额 | — |
| `sit` | Sit down here. | — | — | — |
| `wipe` | Wipe your face. | — | — | — |
| `engrave` | Write on the floor. Omit item_id to choose a tool or fingers. | item_id? | 工具、确认与文本 | — |

### 祈祷、献祭与能力 `abilities`

| 动作 | 含义 | 初始参数 | 常见后续请求 | 独立工具 |
| --- | --- | --- | --- | --- |
| `pray` | Pray for divine help. May be dangerous and takes several turns. | — | 确认 | 是 |
| `offer` | Offer a sacrifice at an altar. Omit item_id to consider the ground. | item_id? | 祭品 | 是 |
| `turn` | Try to turn undead. | — | — | — |
| `enhance` | Review or advance skills. | — | 技能 | — |
| `monster` | Use a special ability of your current form. | direction? target? | 随形态变化 | — |

### 观察与知识 `knowledge`

| 动作 | 含义 | 初始参数 | 常见后续请求 | 独立工具 |
| --- | --- | --- | --- | --- |
| `look` | Examine the current square using the game's senses. | — | 查看确认 | 是 |
| `showtrap` | Examine an already discovered trap. | direction | — | — |
| `attributes` | Review your character's attributes. | — | — | — |
| `conduct` | Check voluntary challenges. | — | — | — |
| `chronicle` | Review major events. | — | — | — |
| `known` | List discovered object types. | — | — | — |
| `overview` | Review remembered dungeon levels. | — | — | — |
| `showgold` | Read finances: wallet, known_stashed and shop accounts with debt and credit. Costs no time. | — | — | — |
| `vanquished` | Review defeated creatures. | — | — | — |
| `genocided` | Review extinct or genocided species. | — | — | — |
| `annotate` | Name the current level. | — | 文本 | — |
| `name` | Choose what to name and answer the following prompts. | — | 菜单、坐标、物品或文本 | — |

### 结束游戏 `game`

| 动作 | 含义 | 初始参数 | 常见后续请求 | 独立工具 |
| --- | --- | --- | --- | --- |
| `quit` | End the game without saving. Requires confirmation. | — | 确认 | 是 |

## 源码中的 171 个具名条目

按 `src/cmd.c` 的 `extcmdlist` 顺序列出，含条件编译、前缀、调试及内部命令。Linux 构建不包含 `bugreport` 和 `saveoptions`，`shell` 与 `suspend` 标记为不可用。
查询类映射仅表示 MCP 提供的相应信息，不保证原界面的全部浏览功能。

| 原命令 | 原版含义 | 输入或用途 | 接入方式 |
| --- | --- | --- | --- |
| `#` | enter and perform an extended command | 命令名 | act |
| `?` | list all extended commands | 命令列表 | list_actions |
| `adjust` | adjust inventory letters | 背包字母编排 | 不开放 |
| `annotate` | name current level | 无初始参数 | act(annotate) |
| `apply` | apply (use) a tool (pick-axe, key, lamp...) | item_id direction? target? | apply |
| `attributes` | show your attributes | 无初始参数 | act(attributes) |
| `autopickup` | toggle the 'autopickup' option on/off | 无初始参数 | act(autopickup) |
| `bugreport` | file a bug report | 发送报告 | 不开放 |
| `call` | name a monster, specific object, or type of object | 菜单、坐标、物品或文本 | act(name) |
| `cast` | zap (cast) a spell | spell_id direction? target? | cast |
| `chat` | talk to someone | direction | chat |
| `chronicle` | show journal of major events | 无初始参数 | act(chronicle) |
| `close` | close a door | direction | close |
| `conduct` | list voluntary challenges you have maintained | 无初始参数 | act(conduct) |
| `debugfuzzer` | start the fuzz tester | 确认与异常处理选择 | 禁用 |
| `dip` | dip an object into something | item_id? | act(dip) |
| `down` | go down a staircase | 无初始参数 | down |
| `drop` | drop an item | item_id count? | drop |
| `droptype` | drop specific item types | 无初始参数 | act(droptype) |
| `eat` | eat something | item_id? | eat |
| `engrave` | engrave writing on the floor | item_id? | act(engrave) |
| `enhance` | advance or check weapon and spell skills | 无初始参数 | act(enhance) |
| `exploremode` | enter explore (discovery) mode | 切换探索模式 | 不开放 |
| `fight` | prefix: force fight even if you don't see a monster | 方向 | attack |
| `fire` | fire ammunition from quiver | direction | fire |
| `force` | force a lock | 无初始参数 | act(force) |
| `genocided` | list monsters that have been genocided or become extinct | 无初始参数 | act(genocided) |
| `glance` | show what type of thing a map symbol corresponds to | 坐标 | inspect |
| `help` | give a help message | 帮助菜单 | 不开放 |
| `herecmdmenu` | show menu of commands you can do here | 当前位置快捷菜单 | 不开放 |
| `history` | show a summary of the game's development | 版本历史 | 不开放 |
| `inventory` | show your inventory | 背包浏览 | observe.inventory |
| `inventtype` | show inventory of one specific item class | 物品类别 | observe.inventory[].class |
| `invoke` | invoke an object's special powers | item_id direction? target? | act(invoke) |
| `jump` | jump to another location | target | act(jump) |
| `kick` | kick something | direction | kick |
| `known` | show what object types have been discovered | 无初始参数 | act(known) |
| `knownclass` | show discovered types for one class of objects | 物品类别 | act(known) 返回全部已知类型 |
| `levelchange` | change experience level | 等级 | 禁用 |
| `lightsources` | show mobile light sources | 无初始参数 | 禁用 |
| `look` | look at what is here | 无初始参数 | look |
| `lookaround` | describe what you can see | 视野 | observe |
| `loot` | loot a box on the floor | direction? | loot |
| `migratemons` | show migrating monsters and migrate N random ones | 筛选、数量（依编译选项） | 禁用 |
| `monster` | use monster's special ability | direction? target? | act(monster) |
| `name` | same as call; name a monster or object or object type | 无初始参数 | act(name) |
| `offer` | offer a sacrifice to the gods | item_id? | offer |
| `open` | open a door | direction | open |
| `options` | show option settings | 配置菜单 | 不开放 |
| `optionsfull` | show all option settings, possibly change them | 完整配置菜单 | 不开放 |
| `overview` | show a summary of the explored dungeon | 无初始参数 | act(overview) |
| `panic` | test panic routine (fatal to game) | 确认 | 禁用 |
| `pay` | pay your shopping bill | target? | act(pay) |
| `perminv` | scroll persistent inventory display | 常驻背包滚动 | 不开放 |
| `pickup` | pick up things at the current location | 无初始参数 | pickup |
| `polyself` | polymorph self | 形态 | 禁用 |
| `pray` | pray to the gods for help | 无初始参数 | pray |
| `prevmsg` | view recent game messages | 历史消息 | 每次返回 messages，历史由客户端保留 |
| `puton` | put on an accessory (ring, amulet, etc) | item_id | act(puton) |
| `quaff` | quaff (drink) something | item_id? | quaff |
| `quit` | exit without saving current game | 无初始参数 | quit |
| `quiver` | select ammunition for quiver | item_id? count? | act(quiver) |
| `read` | read a scroll or spellbook | item_id | read |
| `redraw` | redraw screen | 重绘窗口 | 不开放 |
| `remove` | remove an accessory (ring, amulet, etc) | item_id | act(remove) |
| `repeat` | repeat a previous command | 重复上条输入 | 不开放 |
| `reqmenu` | prefix: request menu or modify command | 下一条命令 | 部分映射到 cautious、force、指定背包物品、定向 loot |
| `retravel` | travel to previously selected travel location | 无初始参数 | act(retravel) |
| `ride` | mount or dismount a saddled steed | direction? | act(ride) |
| `rub` | rub a lamp or a stone | item_id | act(rub) |
| `run` | prefix: run until something interesting is seen | direction | act(run) |
| `rush` | prefix: rush until something interesting is seen | direction | act(rush) |
| `save` | save the game and exit | 存档确认 | save_game |
| `saveoptions` | save the game configuration | 写配置文件 | 不开放 |
| `search` | search for traps and secret doors | turns? force? | search |
| `seeall` | show all equipment in use | 装备查询 | observe.inventory[].equipped |
| `seeamulet` | show the amulet currently worn | 装备查询 | observe.inventory[].equipped |
| `seearmor` | show the armor currently worn | 装备查询 | observe.inventory[].equipped |
| `seerings` | show the ring(s) currently worn | 装备查询 | observe.inventory[].equipped |
| `seetools` | show the tools currently in use | 装备查询 | observe.inventory[].equipped |
| `seeweapon` | show the weapon currently wielded | 装备查询 | observe.inventory[].equipped |
| `shell` | leave game to enter a sub-shell ('exit' to come back) | 系统命令 | 不开放 |
| `showgold` | show gold, possibly shop credit or debt | 无初始参数 | act(showgold) |
| `showspells` | list and reorder known spells | 法术菜单 | observe.spells，只读 |
| `showtrap` | describe an adjacent, discovered trap | direction | act(showtrap) |
| `sit` | sit down | 无初始参数 | act(sit) |
| `stats` | show memory statistics | 无初始参数 | 禁用 |
| `suspend` | push game to background ('fg' to come back) | 挂起进程 | 不开放 |
| `swap` | swap wielded and secondary weapons | 无初始参数 | act(swap) |
| `takeoff` | take off one piece of armor | item_id | takeoff |
| `takeoffall` | remove all armor | 无初始参数 | act(takeoffall) |
| `teleport` | teleport around the level | target? | act(teleport) |
| `terrain` | view map without monsters or objects obstructing it | 图层菜单 | observe.map，玩家已知部分 |
| `therecmdmenu` | menu of commands you can do from here to adjacent spot | 坐标快捷菜单 | 不开放 |
| `throw` | throw something | item_id direction | throw |
| `timeout` | look at timeout queue and hero's timed intrinsics | 无初始参数 | 禁用 |
| `tip` | empty a container | item_id? | act(tip) |
| `toggle` | toggle boolean option | 配置名 | 不开放 |
| `travel` | travel to a specific location on the map | target | travel |
| `turn` | turn undead away | 无初始参数 | act(turn) |
| `twoweapon` | toggle two-weapon combat | 无初始参数 | act(twoweapon) |
| `untrap` | untrap something | direction | untrap |
| `up` | go up a staircase | 无初始参数 | up |
| `vanquished` | list vanquished monsters | 无初始参数 | act(vanquished) |
| `version` | list compile time options for this version of NetHack | 编译信息 | 不开放 |
| `versionshort` | show version and date+time program was built | 版本信息 | 不开放 |
| `vision` | show vision array | 无初始参数 | 禁用 |
| `wait` | rest one move while doing nothing | turns? force? | wait |
| `wear` | wear a piece of armor | item_id | wear |
| `whatdoes` | tell what a command does | 键位帮助 | 不开放 |
| `whatis` | show what type of thing a symbol corresponds to | 坐标或查询 | inspect，仅已知格子 |
| `wield` | wield (put in use) a weapon | item_id? count? | wield |
| `wipe` | wipe off your face | 无初始参数 | act(wipe) |
| `wizborn` | show stats of monsters created | 无初始参数 | 禁用 |
| `wizbury` | bury objs under and around you | 无初始参数 | 禁用 |
| `wizcast` | cast any spell | 法术与目标 | 禁用 |
| `wizcustom` | show customized glyphs | 无初始参数 | 禁用 |
| `wizdetect` | reveal hidden things within a small radius | 无初始参数 | 禁用 |
| `wizdispmacros` | validate the display macro ranges | 无初始参数 | 禁用 |
| `wizfliplevel` | flip the level | 翻转方式 | 禁用 |
| `wizgenesis` | create a monster | 怪物描述 | 禁用 |
| `wizidentify` | identify all items in inventory | 背包浏览与鉴定 | 禁用 |
| `wizintrinsic` | set an intrinsic | 属性多选 | 禁用 |
| `wizkill` | slay a monster | 坐标与确认 | 禁用 |
| `wizlevelport` | teleport to another level | 目标楼层 | 禁用 |
| `wizloaddes` | load and execute a des-file lua script | 关卡脚本 | 禁用 |
| `wizloadlua` | load and execute a lua script | 脚本 | 禁用 |
| `wizobjprobs` | list object generation probabilities | 无初始参数 | 禁用 |
| `wizmakemap` | recreate the current level | 无初始参数 | 禁用 |
| `wizmap` | map the level | 无初始参数 | 禁用 |
| `wizmondiff` | validate the difficulty ratings of monsters | 无初始参数 | 禁用 |
| `wizrumorcheck` | verify rumor boundaries | 无初始参数 | 禁用 |
| `wizseenv` | show map locations' seen vectors | 无初始参数 | 禁用 |
| `wizshownhuuid` | show NHUUID for this game | 无初始参数 | 禁用 |
| `wizsmell` | smell monster | 坐标 | 禁用 |
| `wiztelekinesis` | telekinesis | 坐标与方向 | 禁用 |
| `wizthrowranges` | throw/hurtle range calc | 无初始参数 | 禁用 |
| `wizwhere` | show locations of special levels | 无初始参数 | 禁用 |
| `wizwish` | wish for something | 许愿文本 | 禁用 |
| `wmode` | show wall modes | 无初始参数 | 禁用 |
| `zap` | zap a wand | item_id direction? | zap |
| `movewest` | move west (screen left) | [-1, 0] | move |
| `movenorthwest` | move northwest (screen upper left) | [-1, -1] | move |
| `movenorth` | move north (screen up) | [0, -1] | move |
| `movenortheast` | move northeast (screen upper right) | [1, -1] | move |
| `moveeast` | move east (screen right) | [1, 0] | move |
| `movesoutheast` | move southeast (screen lower right) | [1, 1] | move |
| `movesouth` | move south (screen down) | [0, 1] | move |
| `movesouthwest` | move southwest (screen lower left) | [-1, 1] | move |
| `rushwest` | rush west (screen left) | [-1, 0] | act(rush) |
| `rushnorthwest` | rush northwest (screen upper left) | [-1, -1] | act(rush) |
| `rushnorth` | rush north (screen up) | [0, -1] | act(rush) |
| `rushnortheast` | rush northeast (screen upper right) | [1, -1] | act(rush) |
| `rusheast` | rush east (screen right) | [1, 0] | act(rush) |
| `rushsoutheast` | rush southeast (screen lower right) | [1, 1] | act(rush) |
| `rushsouth` | rush south (screen down) | [0, 1] | act(rush) |
| `rushsouthwest` | rush southwest (screen lower left) | [-1, 1] | act(rush) |
| `runwest` | run west (screen left) | [-1, 0] | act(run) |
| `runnorthwest` | run northwest (screen upper left) | [-1, -1] | act(run) |
| `runnorth` | run north (screen up) | [0, -1] | act(run) |
| `runnortheast` | run northeast (screen upper right) | [1, -1] | act(run) |
| `runeast` | run east (screen right) | [1, 0] | act(run) |
| `runsoutheast` | run southeast (screen lower right) | [1, 1] | act(run) |
| `runsouth` | run south (screen down) | [0, 1] | act(run) |
| `runsouthwest` | run southwest (screen lower left) | [-1, 1] | act(run) |
| `clicklook` | 内部操作 | 查看坐标 | 不直接开放 |
| `mouseaction` | 内部操作 | 点击坐标与操作菜单 | 不直接开放 |
| `altadjust` | 内部操作 | 物品、拆分数量与背包字母 | 不直接开放 |
| `altdip` | 内部操作 | 药水与浸泡物品 | 不直接开放 |
| `alttakeoff` | 内部操作 | 选中的装备 | 不直接开放 |
| `altunwield` | 内部操作 | 解除备用武器 | 不直接开放 |
