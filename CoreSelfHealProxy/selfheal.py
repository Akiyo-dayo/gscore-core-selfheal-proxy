from __future__ import annotations

import time
from pathlib import Path
import re
from typing import Dict, Tuple, Optional

from gsuid_core.bot import Bot
from gsuid_core.logger import logger
from gsuid_core.models import Event
from gsuid_core.sv import SV
from gsuid_core.data_store import get_res_path
from gsuid_core.utils.plugins_config.gs_config import StringConfig
from gsuid_core.utils.plugins_config.models import GSC, GsIntConfig, GsListStrConfig, GsBoolConfig

from gsuid_core.buildin_plugins.core_command.core_update import send_core_update_msg
from gsuid_core.buildin_plugins.core_command.core_restart import send_restart_msg

sv_selfheal = SV("Core自助修复代理", pm=6, priority=0)
sv_selfheal_help = SV("Core自助修复帮助", pm=6, priority=1)

DATA_DIR = get_res_path() / "CoreSelfHealProxy"
DATA_DIR.mkdir(exist_ok=True)
CONFIG_PATH = DATA_DIR / "config.json"

# RULES 语法：
# 触发词=>动作
# 动作支持：
# - restart
# - update:<插件名>
# 示例：
# - core重启=>restart
# - core强制更新xwuid=>update:xwuid
CONFIG_DEFAULT: Dict[str, GSC] = {
    "ENABLE_WHITELIST": GsBoolConfig("启用白名单", "开启后仅白名单用户/群可触发；关闭则所有普通用户可触发", False),
    "ALLOW_USERS": GsListStrConfig("允许用户", "白名单用户ID列表", []),
    "ALLOW_GROUPS": GsListStrConfig("允许群", "白名单群ID列表", []),
    "COOLDOWN_SECONDS": GsIntConfig("冷却秒数", "同一用户同一触发词冷却时间", 30, 600),
    "AUTO_MATCH_CORE_CMD": GsBoolConfig("自动匹配Core命令", "自动识别 core重启 / core强制更新xxx", True),
    "RULES": GsListStrConfig(
        "放行规则",
        "自定义规则：触发词=>动作；动作支持 restart / update:<插件名>",
        ["core强制更新xwuid=>update:xwuid", "core重启=>restart"],
    ),
}

SelfHealConfig = StringConfig("CoreSelfHealProxy", CONFIG_PATH, CONFIG_DEFAULT)
_last_exec: Dict[Tuple[str, str], float] = {}


def _clone_event(ev: Event) -> Event:
    return Event(
        bot_id=ev.bot_id,
        bot_self_id=ev.bot_self_id,
        msg_id=ev.msg_id,
        user_type=ev.user_type,
        group_id=ev.group_id,
        user_id=ev.user_id,
        sender=ev.sender,
        user_pm=ev.user_pm,
        content=ev.content,
        WS_BOT_ID=ev.WS_BOT_ID,
        task_id=ev.task_id,
        task_event=ev.task_event,
        real_bot_id=ev.real_bot_id,
        raw_text=ev.raw_text,
        command=ev.command,
        text=ev.text,
        image=ev.image,
        image_list=ev.image_list,
        image_id=ev.image_id,
        image_id_list=ev.image_id_list,
        at=ev.at,
        at_list=ev.at_list,
        is_tome=ev.is_tome,
        reply=ev.reply,
        file_name=ev.file_name,
        file=ev.file,
        file_type=ev.file_type,
        regex_group=ev.regex_group,
        regex_dict=ev.regex_dict,
    )


def _in_list(target: str, values: list[str]) -> bool:
    return target in {str(v).strip() for v in values}


def _should_proxy(ev: Event) -> bool:
    # 主人命令直接走 GsCore 原生命令 避免重复触发
    return ev.user_pm != 0


def _is_allowed(ev: Event) -> bool:
    enable_whitelist = bool(SelfHealConfig.get_config("ENABLE_WHITELIST", False).data)
    if not enable_whitelist:
        return True

    allow_users = SelfHealConfig.get_config("ALLOW_USERS", []).data or []
    allow_groups = SelfHealConfig.get_config("ALLOW_GROUPS", []).data or []

    if _in_list(str(ev.user_id), allow_users):
        return True

    if ev.group_id and _in_list(str(ev.group_id), allow_groups):
        return True

    return False


def _cooldown_ok(ev: Event, trigger: str) -> tuple[bool, int]:
    cooldown = int(SelfHealConfig.get_config("COOLDOWN_SECONDS", 30).data or 30)
    key = (str(ev.user_id), trigger)
    now = time.time()
    last = _last_exec.get(key, 0)
    remain = int(cooldown - (now - last))
    if remain > 0:
        return False, remain
    _last_exec[key] = now
    return True, 0


def _parse_rules() -> Dict[str, str]:
    rules = SelfHealConfig.get_config("RULES", []).data or []
    out: Dict[str, str] = {}
    for line in rules:
        text = str(line).strip()
        if not text or "=>" not in text:
            continue
        trigger, action = text.split("=>", 1)
        trigger = trigger.strip()
        action = action.strip().lower()
        if trigger and action:
            out[trigger] = action
    return out


def _auto_match_core_cmd(text: str) -> Optional[tuple[str, str]]:
    if text == "core重启":
        return text, "restart"

    # core强制更新xwuid / core强制更新 xwuid
    m = re.match(r"^core强制更新\s*([\w\-]+)$", text)
    if m:
        plugin = m.group(1).strip().lower()
        if plugin:
            return text, f"update:{plugin}"

    return None


def _match_action(ev: Event) -> Optional[tuple[str, str]]:
    text = (ev.raw_text or "").strip()
    if not text:
        return None

    # 1) 先匹配自定义 RULES
    for trigger, action in _parse_rules().items():
        if text == trigger:
            return trigger, action

    # 2) 再自动匹配 GsCore 常用命令
    auto_enabled = bool(SelfHealConfig.get_config("AUTO_MATCH_CORE_CMD", True).data)
    if auto_enabled:
        return _auto_match_core_cmd(text)

    return None


async def _deny(bot: Bot):
    await bot.send("你没有这个自助修复权限\n联系Bot主人把你加到 CoreSelfHealProxy 白名单")


async def _dispatch_action(bot: Bot, ev: Event, action: str):
    delegate_ev = _clone_event(ev)

    if action == "restart":
        delegate_ev.command = "重启"
        delegate_ev.text = ""
        return await send_restart_msg(bot, delegate_ev)

    if action.startswith("update:"):
        plugin = action.split(":", 1)[1].strip()
        if not plugin:
            return await bot.send("规则配置错误：update 动作缺少插件名")
        delegate_ev.command = "强制更新"
        delegate_ev.text = plugin
        return await send_core_update_msg(bot, delegate_ev)

    await bot.send(f"未知动作: {action}")


@sv_selfheal_help.on_fullmatch(("core自助修复帮助",), block=True, prefix=False)
async def selfheal_help(bot: Bot, ev: Event):
    lines = [
        "Core自助修复代理说明:",
        "- Bot主人不会走代理（避免重复触发）",
        "- 普通用户按白名单开关控制",
        "",
        "自动匹配（可关闭 AUTO_MATCH_CORE_CMD）:",
        "- core重启 => restart",
        "- core强制更新xxx => update:xxx",
        "",
        "自定义 RULES:",
    ]
    rules = _parse_rules()
    for trigger, action in rules.items():
        lines.append(f"- {trigger} => {action}")
    lines.append("\n你可以在 WebUI 直接改 RULES")
    await bot.send("\n".join(lines))


@sv_selfheal.on_message(block=False)
async def proxy_by_rules(bot: Bot, ev: Event):
    hit = _match_action(ev)
    if not hit:
        return

    if not _should_proxy(ev):
        return

    trigger, action = hit

    if not _is_allowed(ev):
        return await _deny(bot)

    ok, remain = _cooldown_ok(ev, trigger)
    if not ok:
        return await bot.send(f"操作太快啦 请 {remain}s 后再试")

    logger.info(
        f"[CoreSelfHealProxy] user={ev.user_id} group={ev.group_id} trigger={trigger} action={action}"
    )
    await _dispatch_action(bot, ev, action)
