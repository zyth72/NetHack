# 通过 MCP 操作 NetHack

[操作清单](COMMANDS.md)逐项列出原生命令、输入类型和接入方式。[测试记录](TESTING.md)说明如何复现开局、用杖、观察地图、存档续玩和结算。

一个 stdio 服务同时管理一局游戏。模型用方向、坐标、当前物品实例 ID 和一次性请求 ID 决策。NetHack 负责判定动作、推进时间和结算。服务直接使用引擎的命令函数和玩家可见的语义图层，无需终端、ASCII 地图或键位输入。

## 从仓库根目录构建

在 Linux 上进入包含 `agent/` 的仓库根目录。需要 Git、Bash、GNU Make、C 编译器、Python 3.10 及以上、Jansson 和 zlib 开发包。构建使用仓库里的 Lua。以下命令适用于 Ubuntu 24.04。

```bash
sudo apt-get install build-essential git python3-venv libjansson-dev zlib1g-dev
agent/build.sh
python3 -m venv build/venv
build/venv/bin/python -m pip install -r agent/requirements.txt
agent/serve.sh
```

最后一条命令启动 stdio 服务并等待 MCP 客户端。也可直接用 `build/venv/bin/python -m agent.server`。产物在 `build/agent/`，无需安装到系统目录。编译并行度默认 2，可用 `JOBS=4 agent/build.sh` 调整。切换编译参数时使用干净的构建目录。

如果没有系统安装权限，且其余依赖已经齐全，可以把 Ubuntu 对应架构的 `libjansson-dev` 开发包解到本地。在编译前运行以下命令，将 `/path/to/libjansson-dev.deb` 替换为实际的包路径。

```bash
mkdir -p build/deps
dpkg-deb -x /path/to/libjansson-dev.deb build/deps
export C_INCLUDE_PATH="$PWD/build/deps/usr/include"
export LIBRARY_PATH="$PWD/build/deps/usr/lib/$(gcc -print-multiarch)"
```

支持 `mcpServers` 的客户端可使用下面的配置。将命令换成当前检出中 `agent/serve.sh` 的绝对路径。脚本会自行切换工作目录。

```json
{
  "mcpServers": {
    "nethack": {
      "command": "/absolute/path/to/NetHack/agent/serve.sh"
    }
  }
}
```

## 模型如何操作

1. 用 `new_game({"role":"healer","slot":"demo"})` 开局，或用 `load_game` 续玩。可指定 `name`、`race`、`gender`、`alignment`。默认职业为治疗师，种族取第一个符合条件的种族，未指定的性别与阵营由引擎选择。非法组合会返回错误。
2. 用 `observe({})` 获取完整快照。找出 `inventory` 中 `class == "wand"` 且 `type == "sleep"` 的物品，取其 `item_id`。每局的 ID 可能不同。
3. 调用 `zap` 或 `act`。假设本局的 ID 为 74，向东使用魔杖的两种等价调用如下。

```text
zap({"item_id":74,"direction":[1,0]})
act({"action":"zap","item_id":74,"direction":[1,0]})
```

4. 先处理结果的 `status`。若为 `pending`，按下文回答或取消。若为 `ready`，可直接利用本次结果决策。若为 `ended`，读取 `result`。若为 `saved`，进程已退出，可以重启服务并恢复。
5. 用 `list_actions({"group":"interact"})` 查询一类动作，省略 `group` 可列出所有动作及其必填、可选参数。所有 67 个游戏动作都能用 `act`，以下 30 个也有独立工具。加上开局、存档、查询、回答等共 40 个工具。

| 用途 | 独立游戏工具 |
| --- | --- |
| 探索 | `move`、`travel`、`search`、`wait`、`up`、`down` |
| 战斗 | `attack`、`kick`、`throw`、`fire`、`cast` |
| 物品 | `pickup`、`drop`、`eat`、`quaff`、`read`、`apply`、`zap` |
| 装备 | `wield`、`wear`、`takeoff` |
| 交互 | `open`、`close`、`chat`、`loot`、`untrap` |
| 能力、观察、结束 | `pray`、`offer`、`look`、`quit` |

`direction` 是单位向量 `[dx,dy]`，东为 x 正向，南为 y 正向。移动与攻击使用八方向。适用时可用 `[0,0]` 指自身、`[0,0,-1]` 指上、`[0,0,1]` 指下。`target` 是当前层绝对坐标 `[x,y]`，x 为 1 到 79，y 为 0 到 20。`travel` 只接受已知格子。`move` 可能攻击占位者，可用 `cautious:true` 请求原版谨慎移动。`wait` 和 `search` 接受 1 到 1000 的 `turns`，可能中断。单回合遇险时可明确设置 `force:true`。

每次调用返回 `structuredContent` 和等价 JSON 文本。错误带 `isError` 和 `error`，如 `item_not_in_inventory`、`wrong_item_type`、`stale_request`。原版拒绝动作或行动未奏效也可能只产生游戏消息。留意 `messages`、`turn` 和 `turns_elapsed`。耗时从上个决策点算起，可能为零，也可能因睡眠、负重或持续行动经过多个回合。

## 地图与怪物

`observe`、`inspect` 只读缓存，不耗回合，在等待回答时也可用。`observe({"visible_only":true})` 只列出视野内的地图格子，还可加 `"radius":3` 限制在角色周围三格以内。这两个过滤条件只影响 `map`，怪物列表仍覆盖全部当前感知范围。`inspect({"target":[37,10]})` 返回该处已知的 `cell`、`visible_monster` 或 `sensed_monster`。完全未知时返回 `unknown_location`。

开局、恢复、普通动作和中途请求都会返回角色与当前感知信息，通常不必再调用一次 `observe`。游戏结束后只保留结算。模型可按以下规则维护记忆。

| 字段 | 如何使用 |
| --- | --- |
| `level`、`player` | 当前分支和深度、位置、生命值、能量、护甲等级、属性、饥饿、负重与状态。力量沿用原版的字符串格式，可表示 18/xx。 |
| `map_changes` | `reset` 为真时清空本层缓存，然后删除 `forgotten` 里的坐标，再按 `position` 用 `cells` 中的整格替换旧值。开局、恢复、换层都重置。完整快照在 `observe.map`。 |
| 地图格 | `visible` 表示格子是否在当前视野中。地形、可见物品类别、堆叠、已发现陷阱和危险标记分别见 `terrain`、`object`、`pile`、`trap` 和 `marker`。同一格可以同时有金币和已发现的坑。没有返回的内容不能视作空地。 |
| `here`、`adjacent` | 脚下和已知的相邻格子。每个邻格包含可直接用于移动的 `direction`，有怪物时附 `visible_monster` 或 `sensed_monster`。能感知怪物时仍可能不知道脚下的地形。 |
| `visible_monsters` | 当前实际看见的怪物。每次用整份列表替换。幻觉时只给表象，敌友关系为 `unknown`。 |
| `sensed_monsters` | 通过心灵感应、魔法等察觉的怪物。若能区分感知方式，会给出 `perceived_by`。单纯预警只会产生地图标记和 `warning_level`。 |
| `no_longer_visible_at` | 上次看见的名称和位置。本次该位置已看不见同名怪物，原因可能是移动、遮挡或死亡。 |
| `detections` | 水晶球等短暂探测的结果，按发生时的 `turn`、`level`、`origin` 单独记录。仅本次返回，不要将其合入当前视野。 |
| `monster_reports` | 使用听诊器或探测魔杖时，按引擎报告顺序列出此次测得的生物状态。只在产生报告的那次响应出现，不会把隐形目标加入可见列表。 |

例如，打开东边的门时可能收到以下字段。关门后若视线被挡，豺狼会从 `visible_monsters` 消失，`no_longer_visible_at` 会保留其上次位置。

```json
{
  "map_changes": {
    "reset": false,
    "cells": [{"position":[36,10],"visible":true,"terrain":"open door"}],
    "forgotten": []
  },
  "visible_monsters": [{
    "name":"jackal","attitude":"hostile","activity":"immobile",
    "position":[37,10],"offset":[2,0],"distance":2,"direction":[1,0]
  }],
  "sensed_monsters": []
}
```

上例省略了其他变化格。怪物提供 `position`、相对 `offset`、切比雪夫距离 `distance` 和可知的 `attitude`。只有同行、同列或对角线上的目标才给出单位 `direction`。方向可用于瞄准，沿途仍可能有障碍或其他生物。服务不会跨视野追踪怪物，也不会向模型暴露引擎内部的怪物 ID。

治疗师可以用 `apply({"item_id":49,"direction":[1,0]})` 听诊东侧邻格，先从自己的背包中取得听诊器 ID。若引擎给出了生物状态，`monster_reports` 中会有如下记录。探测魔杖可能一次返回多条。报告中的 `turn` 是测量时刻，目标随后可能移动。`display_name` 使用玩家当时听到或看到的名称，幻觉时也沿用当时的表象。报告不提供隐藏坐标或可供追踪的 ID。

```json
{
  "turn": 1, "display_name": "the jackal", "alignment": "neutral", "size": "small",
  "level": 0, "hp": 4, "max_hp": 4, "armor_class": 7,
  "attitude": "hostile", "activity": "immobile", "conditions": ["invisible"]
}
```

## 物品、法术与临时决策

开局、读档与完整观察返回 `inventory`。其他动作按 `inventory_changes.removed_ids` 删除旧实例，用 `inventory_changes.items` 按 ID 替换或新增。用 `inspect({"item_id":74})` 查看单件物品。背包中的 `name` 沿用角色看到的描述，确认后才给出 `type`、`beatitude` 或魔杖 `charges`。分堆和合并可能改变 ID，地上或袋中的物品不能作为背包物品直接使用。若指定 `count`，须同时指定 `item_id`。ID 失效时不会改用另一件同类物品。

`spells` 给出 `spell_id`、名称、等级、类别、失败率和原版显示的记忆程度。开局、恢复或变化时整表返回。`cast` 使用当前列表中的 `spell_id`。

当 `status == "pending"` 时，保留最新的 `pending.request_id` 并按 `pending.kind` 提交一个回答。使用 `answer({"request_id":"…","choice":"yes"})` 或 `act({"action":"answer","request_id":"…","choice":"yes"})`。取消时用 `cancel({"request_id":"…"})` 或相应的 `act` 形式。

| kind | 除 request_id 以外的回答字段 |
| --- | --- |
| `choice` | `choice` 取自 `options`，选 `amount` 时另带 `count` |
| `item` | 列出的 `item_id`，若 `allow_count` 为真可加 `count`。列出空手选项时可传 `choice:"hands"` |
| `menu` | `selections` 如 `[{"option_id":2,"count":1}]`。仅有数量的条目可指定数量，单选限一项 |
| `direction`、`target` | 同名方向或坐标字段 |
| `text`、`wish` | `text`，限可打印 ASCII 和给出的 `max_length` |

菜单 ID 只在本次请求有效。过期或非法回答不会恢复引擎执行。已发生的代价由 NetHack 保留，例如使用需方向的魔杖，在询问方向前可能已经消耗一次充能。无需方向的魔杖会丢弃多余参数。许愿取消仍遵循原版许愿规则。回答后仍有可能出现下一个请求。遇到无法表示的单字符选择时，服务会尝试取消并报告 `unsupported_prompt`。

## 购物与欠款

用 `act({"action":"showgold"})` 查询角色知道的财务情况，不耗回合。仅这次返回的 `finances` 含钱包金币 `wallet`、已知藏在容器中的金币 `known_stashed`，以及当前楼层有欠款或余额的商店 `accounts`。每条账目给出 `debt`、`credit` 和是否位于该店内的 `current`。幻觉期间省略 `shopkeeper` 姓名。

1. 拾取商品后，在 `inventory_changes.items` 中找带 `unpaid:true` 的商品。`unpaid_price` 是背包显示的当前整堆报价，容器报价可能包含其内未付款的商品。
2. 用 `act({"action":"pay"})` 付款。引擎可能先扣除魔杖使用费等欠款，再询问要买哪些商品。取消后可再次用 `showgold` 核对余额。
3. 付款菜单中，`price` 是该行的总价。`used_up:true` 表示这部分已经消耗。未消耗且在当前背包中的物品提供 `item_id`。按 `option_id` 选择整行付款，不传 `count`。同一堆物品的已消耗部分和剩余部分可能分别列出。

## 存档与退出

- `save_game({})` 保存当前槽位并等待游戏进程退出。`list_saves({})` 列出存档。`load_game({"slot":"demo"})` 在新进程里恢复，成功后按原版规则消耗存档。再次断开前要重新保存。断开连接不会代为存档。
- 槽位默认 `default`，可用 1 到 32 个英文字母、数字、下划线或短横线。默认存放在 `$XDG_STATE_HOME/nethack-agent`，未设置时为 `~/.local/state/nethack-agent`。设置 `NETHACK_AGENT_HOME` 可覆盖。一个槽位不能由两个进程同时使用，开新局不会覆盖已有存档。
- `quit({})` 会触发确认。只有回答 `yes` 才会放弃当前游戏。回答 `no` 或调用 `cancel` 会回到同一回合。死亡、主动退出、逃离和飞升分别对应 `result.outcome` 的 `died`、`quit`、`escaped` 和 `ascended`。结算含原因、回合、得分、金币、等级和深度，进程结束后仍可用 `observe` 读取，直到开始另一局或关闭服务。

## 本地直播与决策回放

直播默认关闭。让 MCP 客户端启动 `agent/serve.sh --live`。如果使用上面的配置，在 `command` 同一级加上 `"args": ["--live"]`。下例假设客户端用 `new_game({"slot":"demo","name":"Iris"})` 开局。另开一个终端，从仓库根目录运行任意一条命令。

| 命令 | 用途 |
| --- | --- |
| `agent/watch.sh demo` | 接入最新画面并跟随游戏，可提前启动等待开局。用 Ctrl+C 离开，游戏继续。 |
| `agent/watch.sh demo --once` | 输出当前画面并退出。 |
| `agent/watch.sh demo --decisions` | 按回合列出玩家主动提供的解说和对应动作。可加 `--from-turn 180`。 |
| `agent/watch.sh demo --replay --delay 0.3` | 从开局回放，每个决策点停留 0.3 秒。加 `--from-turn 180` 可跳过前面的画面，地图仍从头重建。 |

用 `agent/watch.sh demo --replay --from-turn 481 --to-turn 493` 可以只看一段战斗。起止回合都包含在内，同一回合内的多次操作会依次显示。将 `--replay` 换成 `--decisions` 可只读该段解说。

开播后，独立动作、`act`、回答、取消、开局、保存和恢复工具都接受可选的 `decision`。玩家模型可以在探索方向变化、遇敌或处理装备时，写一句基于角色已知信息的公开说明。普通移动可以省略。下例假定 ID 74 是本局已知的睡眠魔杖。

```json
{
  "action": "zap",
  "item_id": 74,
  "direction": [1, 0],
  "decision": "东边三格有敌人，先用睡眠杖让它停下来。"
}
```

`decision` 限 1 到 100 个可打印字符，不能全为空格。服务在调用引擎前移除这个字段，解说本身不消耗回合。观众看到的是玩家为这次行动提交的说明和引擎执行后的回合号。后续动作省略解说时，画面保留上一条并标注原回合。游戏消息独立显示，连续相同的消息合并计数，最多保留最近两条、合计三行。完整消息仍在本地记录中。未开启直播时，工具保留原有参数。

观战程序使用 Python 标准库，只读取本机记录。它根据公开的 `map_changes` 重建地图，按最新观察替换怪物列表。`@` 为角色，`p` 为宠物，`!` 为敌对生物，`o` 为友善生物，`?` 为感知目标、未知关系或预警标记。`+` 为关着的门，`/` 为门口，`*` 为物品，`^` 为陷阱，`<` 和 `>` 分别代表上下楼梯。昏暗格子来自角色记忆。小屏幕优先展示角色周围的地图和最近的生物。可设置 `NO_COLOR=1` 关闭颜色。结算时地图停在最后一次观察。

若希望用 tmux 保留一个只读观战窗口，在仓库根目录创建一次，再从目标终端加入。退出观战时先按 Ctrl+B 再按 D。

```bash
tmux -L nhlive new-session -d -s nethack 'exec agent/watch.sh demo'
tmux -L nhlive set-option -g status off
tmux -L nhlive set-window-option -t nethack window-size smallest
tmux -L nhlive set-hook -g client-attached 'refresh-client -f !ignore-size'
tmux -L nhlive attach -r -t nethack
```

直播记录位于槽位目录的 `watch.jsonl`，新文件权限为 `0600`。存档后重新以 `--live` 恢复同一局会接着记录。在同一槽位开新直播会替换旧记录，需要保留时请事先复制。记录包含角色状态、已知地图变化、感知到的生物、动作参数摘要、解说、提示、游戏消息和结算。只读查询不生成记录。请求 ID、完整菜单、原始文本回答和引擎诊断不写入对应字段。游戏消息和提示可能复述玩家输入，请只在解说和游戏内使用允许旁观者看到的内容。直播无需网络监听，也不会开放额外的控制入口。

## 代码入口

- `actions.py` 与 `schema.py` 定义工具和参数。命令表变化后运行 `python3 -m agent.catalog > agent/COMMANDS.md`。
- `server.py` 负责 MCP 调度和请求有效期。`engine.py` 管理本地子进程与存档。`view.py` 只对公开快照计算增量。
- `broadcast.py` 记录公开事件。`watch.py` 处理只读观战与回放。
- `agent.c`、`port.c` 与 `observe.c` 在 `NH_AGENT` 构建中连接原生指令、决策与可见信息。测试局面只在 `NH_AGENT_TESTS` 构建中存在。普通 MCP 服务固定使用正式构建。
