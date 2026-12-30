"""Generate the command inventory from the engine and the live MCP vocabulary."""

from pathlib import Path
import re

from .actions import ACTIONS

ROOT = Path(__file__).resolve().parents[1]
GROUPS = {
    "explore": "移动与探索",
    "combat": "战斗与施法",
    "items": "物品与消耗品",
    "equipment": "装备",
    "interact": "与环境和生物交互",
    "abilities": "祈祷、献祭与能力",
    "knowledge": "观察与知识",
    "game": "结束游戏",
}

# Input after the first decision depends on the state and the object used.
PROMPTS = {
    "move": "攻击确认等", "up": "离开地牢确认", "teleport": "位置或确认",
    "throw": "确认", "fire": "弹药选择", "cast": "方向、坐标、对象或文本",
    "pickup": "地面物品与数量", "droptype": "类别与物品多选",
    "eat": "地面食物确认或背包物品", "quaff": "水源确认或背包物品",
    "read": "确认、物品、坐标或文本", "apply": "物品、方向、坐标、菜单或确认",
    "zap": "方向、许愿等", "dip": "物品、浸泡介质", "rub": "物品或许愿",
    "tip": "容器、确认", "invoke": "随神器变化", "wield": "物品或空手",
    "puton": "左右手", "quiver": "弹药或清空", "takeoffall": "装备多选",
    "open": "开锁确认", "chat": "对话选项、金额", "loot": "方向、容器与物品多选",
    "untrap": "确认", "force": "确认", "pay": "坐标、账单或金额",
    "engrave": "工具、确认与文本", "pray": "确认", "offer": "祭品",
    "enhance": "技能", "monster": "随形态变化", "look": "查看确认",
    "annotate": "文本", "name": "菜单、坐标、物品或文本", "quit": "确认",
}
EQUIVALENTS = {
    "#": ("命令名", "act"), "?": ("命令列表", "list_actions"),
    "call": ("菜单、坐标、物品或文本", "act(name)"),
    "fight": ("方向", "attack"), "glance": ("坐标", "inspect"),
    "inventory": ("背包浏览", "observe.inventory"),
    "inventtype": ("物品类别", "observe.inventory[].class"),
    "knownclass": ("物品类别", "act(known) 返回全部已知类型"),
    "lookaround": ("视野", "observe"),
    "prevmsg": ("历史消息", "每次返回 messages，历史由客户端保留"),
    "reqmenu": ("下一条命令", "部分映射到 cautious、force、指定背包物品、定向 loot"),
    "save": ("存档确认", "save_game"),
    "showspells": ("法术菜单", "observe.spells，只读"),
    "terrain": ("图层菜单", "observe.map，玩家已知部分"),
    "whatis": ("坐标或查询", "inspect，仅已知格子"),
    **{k: ("装备查询", "observe.inventory[].equipped") for k in (
        "seeall", "seeamulet", "seearmor", "seerings", "seetools", "seeweapon")},
}
EXCLUDED = {
    "adjust": "背包字母编排", "bugreport": "发送报告", "exploremode": "切换探索模式",
    "help": "帮助菜单", "herecmdmenu": "当前位置快捷菜单", "history": "版本历史",
    "options": "配置菜单", "optionsfull": "完整配置菜单", "perminv": "常驻背包滚动",
    "redraw": "重绘窗口", "repeat": "重复上条输入", "saveoptions": "写配置文件",
    "shell": "系统命令", "suspend": "挂起进程", "therecmdmenu": "坐标快捷菜单",
    "toggle": "配置名", "version": "编译信息", "versionshort": "版本信息",
    "whatdoes": "键位帮助",
}
DEBUG_INPUT = {
    "debugfuzzer": "确认与异常处理选择", "levelchange": "等级",
    "migratemons": "筛选、数量（依编译选项）", "panic": "确认",
    "polyself": "形态", "wizcast": "法术与目标", "wizfliplevel": "翻转方式",
    "wizgenesis": "怪物描述", "wizidentify": "背包浏览与鉴定",
    "wizintrinsic": "属性多选", "wizkill": "坐标与确认",
    "wizlevelport": "目标楼层", "wizloaddes": "关卡脚本", "wizloadlua": "脚本",
    "wizsmell": "坐标", "wiztelekinesis": "坐标与方向", "wizwish": "许愿文本",
}
INTERNAL_INPUT = {
    "clicklook": "查看坐标", "mouseaction": "点击坐标与操作菜单",
    "altadjust": "物品、拆分数量与背包字母", "altdip": "药水与浸泡物品",
    "alttakeoff": "选中的装备", "altunwield": "解除备用武器",
}
DIRECTIONS = {
    "west": [-1, 0], "northwest": [-1, -1], "north": [0, -1], "northeast": [1, -1],
    "east": [1, 0], "southeast": [1, 1], "south": [0, 1], "southwest": [-1, 1],
}


def source_commands():
    text = (ROOT / "src/cmd.c").read_text()
    table = text.split("struct ext_func_tab extcmdlist[] = {")[1].split("/* sentinel */")[0]
    table = re.sub(r"/\*.*?\*/", "", table, flags=re.S)
    return re.findall(r'^    \{ .*?,\s*"([^"]+)"(.*?)\},', table, flags=re.S | re.M)


def route(name, entry):
    if "WIZMODECMD" in entry:
        return DEBUG_INPUT.get(name, "无初始参数"), "禁用"
    if "INTERNALCMD" in entry:
        return INTERNAL_INPUT[name], "不直接开放"
    if "MOVEMENTCMD" in entry:
        verb = next(k for k in ("move", "run", "rush") if name.startswith(k))
        direction = DIRECTIONS[name[len(verb):]]
        return str(direction), verb if ACTIONS[verb].tool else f"act({verb})"
    if name in ACTIONS:
        spec = ACTIONS[name]
        return spec.params or "无初始参数", name if spec.tool else f"act({name})"
    if name in EQUIVALENTS:
        return EQUIVALENTS[name]
    return EXCLUDED[name], "不开放"


def render():
    entries = source_commands()
    count = sum(a.tool for a in ACTIONS.values())
    lines = [
        "# NetHack 操作清单", "",
        "由 `python3 -m agent.catalog` 生成。修改 `agent/actions.py` 或命令表后请重新生成。",
        "",
        f"## 给模型的 {len(ACTIONS)} 个游戏动作", "",
        f"全部可通过 `act` 调用，{count} 个另有同名独立工具。参数尾部的 `?` 表示可省略。",
        "游戏中随时可能出现确认。由引擎决定是否追问，用最新的 `request_id` 回答或取消。",
        "下表表示已接入的入口。具体场景的验证范围见[测试记录](TESTING.md)。",
        "",
        "开局、观察、存档、恢复及决策工具见[接口说明](README.md)。",
    ]
    for group, title in GROUPS.items():
        lines.extend(["", f"### {title} `{group}`", "",
                      "| 动作 | 含义 | 初始参数 | 常见后续请求 | 独立工具 |",
                      "| --- | --- | --- | --- | --- |"])
        for name, spec in ACTIONS.items():
            if spec.group == group:
                lines.append(f"| `{name}` | {spec.description} | {spec.params or '—'} | "
                             f"{PROMPTS.get(name, '—')} | {'是' if spec.tool else '—'} |")
    lines.extend(["", f"## 源码中的 {len(entries)} 个具名条目", "",
                  "按 `src/cmd.c` 的 `extcmdlist` 顺序列出，含条件编译、前缀、调试及内部命令。"
                  "Linux 构建不包含 `bugreport` 和 `saveoptions`，`shell` 与 `suspend` 标记为不可用。",
                  "查询类映射仅表示 MCP 提供的相应信息，不保证原界面的全部浏览功能。",
                  "", "| 原命令 | 原版含义 | 输入或用途 | 接入方式 |", "| --- | --- | --- | --- |"])
    for name, entry in entries:
        descriptions = re.findall(r'"([^"]*)"', entry)
        label = descriptions[0] if descriptions else "内部操作"
        inputs, action = route(name, entry)
        lines.append(f"| `{name}` | {label} | {inputs} | {action} |")
    return "\n".join(lines) + "\n"


if __name__ == "__main__":
    print(render(), end="")
