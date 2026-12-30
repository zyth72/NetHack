# MCP 验收记录

测试基于 NetHack 5.0.1 的 `08eef34d844507c0da7366bb3d06edfd60bedc28`。操作契约见[接口说明](README.md)，每条原版命令的接入情况见[操作清单](COMMANDS.md)。

## 从干净检出复现

在包含本地 `agent-runtime` 分支的仓库根目录运行。新检出使用独立的编译目录、Python 环境和存档。常规 Linux 环境只需安装一次系统依赖。

```bash
sudo apt-get install build-essential git python3-venv libjansson-dev zlib1g-dev
checkout="build/clean-$(git rev-parse --short agent-runtime)"
git clone --local --branch agent-runtime . "$checkout"
cd "$checkout"
git rev-parse HEAD
agent/build.sh
agent/build.sh --test
python3 -m venv build/venv
build/venv/bin/python -m pip install -r agent/requirements-test.txt
build/venv/bin/python -m pytest -qs agent/tests --tb=short
git status --short
```

若使用 uv，在两个构建步骤后用下面两条命令代替 `venv` 和 `pip` 两步。

```bash
uv venv --python /usr/bin/python3 build/venv
uv pip install --python build/venv/bin/python -r agent/requirements-test.txt
```

单独运行首个里程碑、地图反馈、整局或观战测试时，可选用下列命令。无需手动启动服务，也不需要终端。

```bash
build/venv/bin/python -m pytest -qs agent/tests/test_mcp.py::test_wand_mcp agent/tests/test_engine.py::test_exact_wand_and_lazy_direction
build/venv/bin/python -m pytest -qs agent/tests/test_engine.py::test_wand_failure_consumes_turn_but_not_direction agent/tests/test_engine.py::test_unpaid_wand_usage_and_payment agent/tests/test_mcp.py::test_shop_mcp
build/venv/bin/python -m pytest -qs agent/tests/test_mcp.py::test_map_deltas_mcp agent/tests/test_mcp.py::test_door_mcp
build/venv/bin/python -m pytest -qs agent/tests/test_mcp.py::test_monster_reports_mcp agent/tests/test_engine.py::test_stethoscope_uses_displayed_name
build/venv/bin/python -m pytest -qs agent/tests/test_mcp.py::test_restart_then_die agent/tests/test_mcp.py::test_quit_mcp agent/tests/test_mcp.py::test_ascension_mcp
build/venv/bin/python -m pytest -q agent/tests/test_watch.py
```

## 如何判断通过

| 范围 | 测试依据 |
| --- | --- |
| 真实 MCP | [test_mcp.py](tests/test_mcp.py) 使用官方 SDK 的 `stdio_client` 和 `ClientSession`，初始化、列工具并调用工具。核对 `structuredContent`、文本 JSON 和错误标志。4 项使用正式版，开门、听诊与探测、购物、飞升使用受控开局。 |
| 魔杖 | 治疗师通过 `new_game → observe → act` 按背包实例 ID 向东使用睡眠杖。[test_engine.py](tests/test_engine.py) 另由测试引擎直接读取各杖的 `spe`，核对同类两根杖、错误类型、无效 ID、已丢弃或装袋、超负重、无需方向、取消与许愿。 |
| 空杖与反噬 | 测试版用固定的游戏随机种子触发空杖未能挤出最后一次充能、诅咒魔杖爆炸两种情形。核对回合、生命、物品消失及另一根同类杖的充能。随后使用另一根杖，必须重新询问方向。 |
| 商店 | 在测试商店从地面拾取第二根睡眠杖，按 ID 使用。对比背包报价、引擎内的使用费、`showgold` 欠款和付款前后的钱包。取消商品选择后使用费仍已缴纳。MCP 另测两瓶水喝掉一瓶后，按 `used_up` 和 `item_id` 区分同名账单，拒绝指定部分数量，最终全额结清。 |
| 原生交互 | 测试 13 个职业，覆盖行走、寻路、战斗、穿脱、选择左右手戴戒指、进食、施法、发射、刻字、祈祷确认、堆叠拆分和合并、上下楼、重复行动、拒绝过期回答。 |
| 地图与感知 | 按 `reset → forgotten → cells` 重建本层地图，与 `observe` 逐格比对。验证开关门、看见和失去目标、发现暗门和陷阱、物品盖住已知陷阱或楼梯、隐形、拟态、幻觉、心灵感应、预警与短暂探测。 |
| 听诊与探测 | 听诊隐形豺狼，再用探测魔杖同时检查豺狼和蝾螈。逐条核对 `monster_reports` 与原版状态消息中的名称、阵营、体型、等级、生命和护甲值。验证幻觉名称与原版一致、未标明隐藏坐标、未将目标加入可见列表，后续观察和动作不会复用旧报告。 |
| 持续游玩 | 保存后等引擎退出，关闭整个 MCP 服务，启动新服务恢复同一角色。核对楼层、位置、生命、回合、背包和法术，恢复后继续行动。每个决策点都核对地图增量、脚下、邻格与两份怪物列表，直到自然死亡。另测主动退出和飞升。 |
| 命令覆盖 | [test_catalog.py](tests/test_catalog.py) 校验生成的清单和正式二进制的 `--commands` 输出。逐一调用全部 67 个动作，验证能到达下一次决策。原版拒绝不适用的操作也属于合法结果。 |
| 直播与解说 | [test_watch.py](tests/test_watch.py) 用独立槽位和真实 MCP 服务验证默认关闭、动作附带解说、过期回答、存档重启后续播、主动退出和同槽新局。按直播事件重建地图，与 `observe` 逐格核对。另测临时写入失败后重新同步、半行、文件替换、控制字符、窄屏显示和命令行回放。 |
| 隔离 | `NH_AGENT_TESTS` 只在测试构建中启用。[fixtures.c](fixtures.c) 准备局面，诊断信息保留在测试进程。MCP 不接受测试场景参数，不暴露隐藏充能。键盘或鼠标输入回调一经调用就会使测试失败。 |

## 实测环境与输出

2026-12-30，Ubuntu 24.04.5 x86_64，GCC 13.3.0，GNU Make 4.3，Python 3.12.3，mcp 1.30.0，pytest 9.2.0，anyio 4.17.0，jsonschema 4.26.0。验证机使用 uv 0.13.7，Jansson 头文件和库由解包的 Ubuntu `libjansson-dev 2.14-2build2` 提供。系统已安装开发包时无需单独设置路径。

从本地 `agent-runtime` 分支重新克隆 `3ab163aae`，分别冷构建正式版和测试版，在新建的 Python 环境中运行，131 项全部通过。构建和测试后 `git status --short` 输出为空。以下是该次运行摘要。物品 ID、位置、怪物、回合和死因会变化，断言检查各次调用之间的关系。

```text
MCP zap east 80 initial charges 6 turns 1 status ready
Saved {'branch': 'The Dungeons of Doom', 'depth': 1} position [74, 2] turn 2 hp 13 inventory stacks 12
Restored and died {'outcome': 'died', 'reason': 'kobold zombie', 'name': 'Iris', 'turn': 196, 'score': 4, 'gold': 1606, 'experience_level': 1, 'depth': 1} verified decisions 55
MCP quit {'outcome': 'quit', 'reason': 'quit', 'name': 'Agent', 'turn': 1, 'score': 0, 'gold': 1069, 'experience_level': 1, 'depth': 1}
MCP drop [24, 5] changed cells 1 visible ['newt', 'little dog']
MCP door, move, attack {'position': [37, 10], 'name': 'jackal', 'attitude': 'hostile', 'activity': 'immobile', 'offset': [2, 0], 'distance': 2, 'direction': [1, 0]}
MCP shop 92 used 5 intact 5 wallet 1471 -> 1461
MCP controlled ascension {'outcome': 'ascended', 'reason': 'ascended', 'name': 'Vega', 'turn': 1, 'score': 0, 'gold': 1371, 'experience_level': 1, 'depth': -5}
131 passed in 15.64s
```

睡眠射线可能反弹使角色沉睡，原版引擎会一直推进到下一次决策或死亡。实测有一局耗时 91 回合。在受控空房间里，向东用杖消耗一次充能并经过一回合。开门测试从 `adjacent` 选中门，根据返回的 `visible_monsters` 发现距离两格的敌对豺狼，向目标移动一步再近战。

在同一干净检出中，另将空杖、反噬、欠费魔杖和同名商品结账各跑了 60 次。60 轮均输出 `4 passed`，共 240 局。前两项固定触发指定结果，重复运行检查局面能否稳定复现。最后一项每轮都重启真实 MCP 服务。可用以下命令重复验证。

```bash
(
  set -e
  for i in $(seq 1 60); do
    build/venv/bin/python -m pytest -q --tb=short \
      agent/tests/test_engine.py::test_wand_failure_consumes_turn_but_not_direction \
      agent/tests/test_engine.py::test_unpaid_wand_usage_and_payment \
      agent/tests/test_mcp.py::test_shop_mcp
  done
)
```

增强后的存档续玩流程另跑 15 局，累计核对 1,976 个决策点，均到达自然死亡并取得结算。用 GCC AddressSanitizer 和 UndefinedBehaviorSanitizer 跑过引擎与命令清单的 107 项测试，未见相关诊断，未检查内存泄漏。普通 Linux `linux-minimal` 终端版本也已编译链接通过。

## 直播验证

用 `agent/serve.sh --live` 启动实际游戏后，在 50 列 × 44 行的只读 tmux 终端观察。第 32 和 180 回合分别存档、关闭 MCP 客户端并恢复原局。第 180 回合起，客户端在关键操作上附带 `decision`。第 182 回合的东向攻击、对应解说和击杀消息同时显示。将同一局前 294 个事件（含 56 条决策解说）分别按 50×44、80×24、37×30 和 44×40 渲染，逐帧检查尺寸与角色标记，均未越界。游戏消息最多两条、合计三行，连续重复的内容合并计数。

在侏儒矿坑遇到侏儒首领时，第 481 回合先向东使用听诊器，再用本局物品 ID 65 的睡眠魔杖向东射击。第 482 回合收到 `The sleep ray hits the gnome lord.`。第 487 回合再次听诊，确认对方无法移动。第 491 回合击杀首领，升到 3 级。用 `agent/watch.sh live --replay --from-turn 481 --to-turn 493` 在录制机复核到 16 个决策点，其中有 9 条玩家解说。

自动测试不依赖上述实况记录。故障测试故意把临时目录内的 `watch.jsonl` 建成目录，使用 `-s` 时会看到预期的 `NetHack spectator output failed`。测试核对引擎仍能行动，故障解除后发出完整地图。

## 验证边界

- 自然死亡测试在普通随机局恢复后先等待两回合，再从邻格信息选择行动，最多探索 40 步，之后反复等待直至死亡。它验证无人值守的操作、存档与结算流程，未评测求生策略。
- 飞升测试在测试引擎中准备真正的护符，将角色放到星界同阵营高坛。客户端用 `offer` 交出护符，经原版献祭和结算逻辑得到 `ascended`。尚未从普通随机开局走完全程飞升。
- 已验证公开动作的入口和表中列出的场景。未穷尽所有神器、多商店与容器账单、特殊变形、分支谜题及组合提示。无法表达的单字符询问会尝试取消并报告 `unsupported_prompt`。
