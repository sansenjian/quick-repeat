# quick-repeat

> 轻量级 MaiBot 智能复读插件，开箱即用，自动判断最佳复读时机

[![Version](https://img.shields.io/badge/version-1.1.0-blue.svg)](https://github.com/sansenjian/quick-repeat)
[![License](https://img.shields.io/badge/license-MIT-green.svg)](LICENSE)
[![MaiBot](https://img.shields.io/badge/MaiBot-%E2%89%A50.10.1-orange.svg)](https://github.com/Maim-with-u/MaiBot)
[![Author](https://img.shields.io/badge/author-sansenjian-purple.svg)](https://github.com/sansenjian)

## ✨ 特性

- 🎯 **智能检测** - 可配置重复消息数量（默认 3 条），自动判断复读时机
- ⏱️ **智能冷却** - 基于内容哈希的冷却机制，每条消息独立冷却
- 🛡️ **防刷屏保护** - 可选的单用户检测，防止单人刷屏触发复读
- 🎭 **防模仿功能** - 检测并回应用户模仿行为（可选，实验性功能）
- ⚙️ **灵活配置** - 3 个核心配置项，简单易懂
- 🚀 **开箱即用** - 安装即可使用，无需复杂配置

## 📦 安装

### 方法 1：直接安装（推荐）

1. 将 `quick-repeat` 文件夹复制到 `MaiBot/plugins/` 目录
2. 重启 MaiBot
3. 插件会自动生成配置文件 `config.toml`

### 方法 2：Git 克隆

```bash
cd MaiBot/plugins/
git clone https://github.com/sansenjian/quick-repeat.git
```

### 验证安装

启动 MaiBot 后，查看日志中是否有：
```
[quick-repeat] 事件处理器已初始化
```

## 🚀 快速开始

### 默认行为

插件安装后即可使用，默认配置：
- 连续 **3 条** 相同消息触发复读
- 需要至少 **2 个不同用户** 发送
- 复读后 **5 分钟** 内不会重复复读相同内容

**示例：**
```
用户A: 你好
用户B: 你好
用户C: 你好
机器人: 你好  ← 自动复读
```

### 工作原理

```
消息队列（滑动窗口）
┌─────────────────────────────┐
│ [消息1] [消息2] [消息3]      │
└─────────────────────────────┘
         ↓
    检测重复？
         ↓
    检查用户数？
         ↓
    检查冷却？
         ↓
      复读！
```

## 📖 使用场景

### 场景 1：多用户复读（默认）

**配置：** `check_single_user = true`（默认）

```
用户A: 你好
用户B: 你好
用户C: 你好
机器人: 你好  ✅ 复读
```

### 场景 2：单用户模式

**配置：** `check_single_user = false`

```toml
[repeat_config]
check_single_user = false
```

```
用户A: 你好
用户A: 你好
用户A: 你好
机器人: 你好  ✅ 复读（允许单用户）
```

### 场景 3：防刷屏保护

**配置：** `check_single_user = true`（默认）

```
用户A: 你好
用户A: 你好
用户A: 你好
机器人: （不复读） ❌ 单用户刷屏
```

### 场景 4：冷却机制

**配置：** `cooldown_seconds = 300`（默认 5 分钟）

```
用户A: 你好
用户B: 你好
用户C: 你好
机器人: 你好  ✅ 第一次复读

[5 分钟内]
用户D: 你好
用户E: 你好
用户F: 你好
机器人: （不复读） ❌ 冷却期内

[5 分钟后]
用户G: 你好
用户H: 你好
用户I: 你好
机器人: 你好  ✅ 冷却结束，可以复读
```

**重要说明：** 冷却是针对**单条消息内容**的，不是全局冷却。

例如：
```
复读"你好"后 → "你好"进入冷却
但仍可以复读"再见" → "再见"没有冷却
```

## ⚙️ 配置详解

配置文件位置：`MaiBot/plugins/quick-repeat/config.toml`

### 完整配置示例

```toml
[plugin]
enabled = true              # 是否启用插件
config_version = "1.1.0"    # 配置版本（自动管理）

[repeat_config]
# 触发复读所需的重复消息数量
repeat_count = 3

# 是否检测单用户刷屏
# true: 需要至少 2 个不同用户才会触发复读
# false: 单个用户也可以触发复读
check_single_user = true

# 冷却时间（秒）
# 复读后，相同内容在此时间内不会再次复读
# 0 表示无冷却时间
cooldown_seconds = 300

[anti_mimic]
# 防模仿功能（实验性，未充分测试）
enabled = false

# 防模仿回应消息列表（随机选择）
replies = [
    "学我说话？",
    "别学我~",
    "你在模仿我吗？"
]
```

### 配置项说明

#### 1. repeat_count（重复消息数量）

**类型：** 整数  
**默认值：** 3  
**说明：** 触发复读所需的连续相同消息数量

**推荐配置：**

| 群聊类型 | 推荐值 | 说明 |
|---------|-------|------|
| 活跃群聊 | 3-4 | 消息频繁，避免过度复读 |
| 普通群聊 | 2-3 | 平衡触发频率 |
| 安静群聊 | 2 | 消息较少，降低触发难度 |
| 测试环境 | 2 | 方便测试 |

**示例：**
```toml
# 降低触发难度（2 条消息即可触发）
repeat_count = 2

# 提高触发难度（5 条消息才触发）
repeat_count = 5
```

#### 2. check_single_user（单用户检测）

**类型：** 布尔值  
**默认值：** true  
**说明：** 是否检测单用户刷屏

**推荐配置：**

| 使用场景 | 推荐值 | 说明 |
|---------|-------|------|
| 公共群聊 | true | 防止单人刷屏触发复读 |
| 私人群聊 | false | 允许单用户触发 |
| 测试环境 | false | 方便单人测试 |

**示例：**
```toml
# 允许单用户触发复读
check_single_user = false

# 需要多用户才能触发（默认）
check_single_user = true
```

#### 3. cooldown_seconds（冷却时间）

**类型：** 整数  
**默认值：** 300（5 分钟）  
**说明：** 复读后的冷却时间，防止短时间内重复复读相同内容

**重要：** 冷却是基于**消息内容哈希**的，每条不同的消息有独立的冷却时间。

**推荐配置：**

| 群聊类型 | 推荐值（秒） | 说明 |
|---------|------------|------|
| 活跃群聊 | 180-300 | 3-5 分钟，避免频繁复读 |
| 普通群聊 | 300-600 | 5-10 分钟，平衡体验 |
| 安静群聊 | 60-180 | 1-3 分钟，增加互动 |
| 无限制 | 0 | 不推荐，可能过度复读 |

**示例：**
```toml
# 增加冷却时间，降低复读频率
cooldown_seconds = 600  # 10 分钟

# 减少冷却时间，提高复读频率
cooldown_seconds = 120  # 2 分钟

# 无冷却时间（不推荐）
cooldown_seconds = 0
```

### 常见配置组合

#### 配置 1：活跃群聊（推荐）

```toml
[repeat_config]
repeat_count = 3           # 需要 3 条消息
check_single_user = true   # 防止单人刷屏
cooldown_seconds = 300     # 5 分钟冷却
```

#### 配置 2：测试环境

```toml
[repeat_config]
repeat_count = 2           # 降低触发难度
check_single_user = false  # 允许单用户
cooldown_seconds = 60      # 1 分钟冷却
```

#### 配置 3：安静群聊

```toml
[repeat_config]
repeat_count = 2           # 降低触发难度
check_single_user = true   # 保持防刷屏
cooldown_seconds = 120     # 2 分钟冷却
```

#### 配置 4：高频复读（不推荐）

```toml
[repeat_config]
repeat_count = 2           # 容易触发
check_single_user = false  # 允许单用户
cooldown_seconds = 0       # 无冷却
```

### 禁用插件

```toml
[plugin]
enabled = false
```

## 🔧 故障排除

### 问题 1：插件不工作

**症状：** 满足条件但不复读

**排查步骤：**

1. **检查插件是否启用**
   ```toml
   [plugin]
   enabled = true  # 确保为 true
   ```

2. **查看日志**
   
   启动时应该看到：
   ```
   [quick-repeat] 事件处理器已初始化
   ```
   
   如果没有，说明插件未加载成功。

3. **确认触发条件**
   
   - ✅ 连续 N 条相同消息（默认 3 条）
   - ✅ 如果 `check_single_user = true`，需要至少 2 个不同用户
   - ✅ 不在冷却期内（默认 5 分钟）

4. **检查配置文件**
   
   确保 `config.toml` 格式正确，没有语法错误。

### 问题 2：复读频率太高

**症状：** 机器人复读太频繁

**解决方案：**

```toml
[repeat_config]
# 增加触发难度
repeat_count = 4

# 增加冷却时间
cooldown_seconds = 600  # 10 分钟
```

### 问题 3：复读频率太低

**症状：** 很少触发复读

**解决方案：**

```toml
[repeat_config]
# 降低触发难度
repeat_count = 2

# 允许单用户触发（如果适用）
check_single_user = false

# 减少冷却时间
cooldown_seconds = 120  # 2 分钟
```

### 问题 4：单用户测试无法触发

**症状：** 一个人测试时无法触发复读

**解决方案：**

```toml
[repeat_config]
# 禁用单用户检测
check_single_user = false
```

### 问题 5：command_response 警告

**症状：** 日志中出现 `WARNING - 收到未注册的自定义消息类型: command_response`

**说明：** 这是正常的系统日志，不影响功能，可以安全忽略。

**原因：** 插件发送消息时，MaiBot 内部会产生 `command_response` 消息，但没有专门的处理器。

**如果想消除警告：** 调整日志级别（不推荐，因为这不是错误）

### 问题 6：配置修改不生效

**症状：** 修改配置后没有变化

**解决方案：**

1. 保存配置文件
2. 重启 MaiBot
3. 查看日志确认插件重新加载

### 调试技巧

**启用调试日志：**

查看日志中的 `[quick-repeat]` 标签，了解插件运行状态：

```
[quick-repeat] 事件处理器已初始化
[quick-repeat] 收到消息，类型: MaiMessages
[quick-repeat] 复读: 你好
```

**常见日志消息：**

| 日志消息 | 说明 |
|---------|------|
| `事件处理器已初始化` | 插件加载成功 |
| `消息内容提取失败` | 无法从消息对象提取内容 |
| `发送者ID提取失败` | 无法获取发送者信息 |
| `复读: xxx` | 成功触发复读 |
| `无法获取 stream_id` | 消息发送失败 |

## 🆚 与 repeat_plugin 的对比

| 特性 | repeat_plugin | quick-repeat |
|------|---------------|--------------|
| **配置复杂度** | 高（多个概率参数） | 低（3 个核心配置） |
| **触发机制** | 基于概率 | 基于智能算法 |
| **防刷屏** | 需要配置 | 自动检测（可选） |
| **冷却机制** | 基于时间 | 基于内容哈希 |
| **防模仿** | 无 | 有（实验性） |
| **开箱即用** | 需要调参 | 安装即用 |
| **可预测性** | 低（随机概率） | 高（确定性算法） |
| **适用场景** | 需要随机性 | 需要稳定性 |

**选择建议：**

- 如果你想要**简单、稳定、可预测**的复读功能 → 选择 `quick-repeat`
- 如果你想要**随机性、概率控制**的复读功能 → 选择 `repeat_plugin`

## 🔒 隐私与安全

- ✅ 插件不收集任何用户数据
- ✅ 所有数据仅存储在本地内存中
- ✅ 不向外部服务器发送任何信息
- ✅ 开源代码，可自行审查

## 🤝 贡献

欢迎贡献代码、报告问题或提出建议！

### 报告问题

在 [GitHub Issues](https://github.com/sansenjian/quick-repeat/issues) 提交问题时，请包含：

1. MaiBot 版本
2. 插件版本
3. 配置文件内容
4. 相关日志
5. 问题描述和复现步骤

### 提交代码

1. Fork 本仓库
2. 创建功能分支 (`git checkout -b feat/amazing-feature`)
3. 提交更改 (`git commit -m '添加某个功能'`)
4. 推送到分支 (`git push origin feat/amazing-feature`)
5. 创建 Pull Request

## 📄 许可证

本项目采用 [MIT License](LICENSE) 开源协议。

## 🙏 致谢

- [MaiBot](https://github.com/Maim-with-u/MaiBot) - 优秀的 QQ 机器人框架
- 所有贡献者和用户

## 📞 联系方式

- GitHub: [@sansenjian](https://github.com/sansenjian)
- Issues: [提交问题](https://github.com/sansenjian/quick-repeat/issues)

---

<div align="center">

**版本：** 1.1.0  
**兼容性：** MaiBot ≥ 0.10.1  
**更新日期：** 2025-01-18

Made with ❤️ by sansenjian

</div>

## 📝 更新日志

### v1.1.0 (2025-01-18)

**新增功能：**
- ✨ 可配置重复消息数量（`repeat_count`）
- ✨ 可选的单用户检测开关（`check_single_user`）
- 🔧 增强消息提取功能，支持多种字段格式
- 🔧 修复消息发送逻辑

**改进：**
- 📝 完善配置说明和提示信息
- 📝 重构 README 文档，增加详细示例
- 🐛 修复消息提取失败的问题
- 🐛 修复消息发送失败的问题

**技术细节：**
- 配置版本：1.0.0 → 1.1.0
- 支持动态配置读取
- 优化代码结构和注释

### v1.0.0 (2025-01-17)

- 🎉 初始版本发布
- 🎯 基础复读功能
- ⏱️ 冷却机制
- 🛡️ 防刷屏保护
- 🎭 防模仿功能（实验性）
