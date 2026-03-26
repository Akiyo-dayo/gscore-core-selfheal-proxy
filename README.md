# GsCore CoreSelfHealProxy

一个给 GsCore 用的“窄权限自助修复代理插件”。

目标：
- 不下放整组 Bot 主人权限
- 只放行“指定自修复动作”给普通用户
- 避免 Bot 主人触发重复执行

---

## 功能

- 代理 `core重启`
- 代理 `core强制更新xxx`
- 支持自定义规则 `RULES`
- 支持自动匹配 Core 常用命令
- 支持冷却
- 支持白名单开关
- **Bot 主人不走代理**（避免重复触发）

---

## 目录结构

```text
CoreSelfHealProxy/
  ├─ __init__.py
  └─ selfheal.py
```

---

## 安装

把 `CoreSelfHealProxy` 目录放到：

```text
gsuid_core/gsuid_core/plugins/CoreSelfHealProxy/CoreSelfHealProxy
```

然后重启 GsCore。

---

## WebUI 可配置项

插件会生成配置到 `data/CoreSelfHealProxy/config.json`，并可在 GsCore WebUI 修改。

### 1) `ENABLE_WHITELIST`（默认 false）
- `false`：所有普通用户都可触发
- `true`：仅白名单可触发

### 2) `ALLOW_USERS`
- 用户白名单（QQ号字符串列表）

### 3) `ALLOW_GROUPS`
- 群白名单（群号字符串列表）

### 4) `COOLDOWN_SECONDS`
- 同一用户同一触发词冷却秒数

### 5) `AUTO_MATCH_CORE_CMD`（默认 true）
开启后自动识别：
- `core重启` => `restart`
- `core强制更新xxx` => `update:xxx`

### 6) `RULES`
自定义规则列表，格式：

```text
触发词=>动作
```

动作支持：
- `restart`
- `update:<插件名>`

示例：

```text
core强制更新xwuid=>update:xwuid
core重启=>restart
```

---

## 原理说明

插件监听消息后按顺序处理：

1. 命中 `RULES` 或自动匹配规则
2. 若发送者是 Bot 主人（`user_pm == 0`）则**直接跳过代理**
3. 普通用户进行白名单校验（由 `ENABLE_WHITELIST` 决定是否启用）
4. 冷却检查
5. 调用 GsCore 内置函数执行动作：
   - 重启：`send_restart_msg`
   - 更新：`send_core_update_msg`

这样可实现“只开放特定修复动作”，避免下放完整高权限。

---

## 可用指令

- `core自助修复帮助`
- 以及你在 `RULES` / 自动匹配里允许的触发词

---

## 注意事项

- 这是权限代理插件，不替代 GsCore 原有权限系统
- 建议保留冷却，防止误触连发
- 建议在群里使用时配合 `ALLOW_GROUPS`
