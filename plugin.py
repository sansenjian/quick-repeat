"""
quick-repeat 插件 - 智能复读机器人

一个轻量级的 MaiBot 复读插件，采用"开箱即用"的设计理念。
插件通过智能算法自动判断最佳复读时机，无需用户调整复杂的概率参数。

核心功能：
- 消息队列追踪：维护最近 N 条消息的滑动窗口，实时检测重复模式
- 基于哈希的冷却：使用消息内容哈希值管理冷却状态，避免重复复读
- 发送者去重：通过用户 ID 集合防止单用户刷屏
- 最小化配置：只保留 2 个核心配置项（enabled、cooldown_seconds）
- 可选防模仿：独立的防模仿功能模块，默认关闭
"""

from typing import List, Tuple, Type, Optional, Dict, Any
import hashlib
import time
import random

from src.common.logger import get_logger
from src.plugin_system import (
    ConfigField,
    BasePlugin,
    register_plugin,
    BaseEventHandler,
    EventType,
)

# ---------- 日志记录器 ----------
logger = get_logger("quick_repeat")

# ---------- 常量定义 ----------
QUEUE_SIZE: int = 3  # 消息队列大小（连续 3 条相同消息触发复读）


# ---------- 工具函数 ----------
def _get_content_hash(content: str) -> str:
    """
    计算消息内容的哈希值
    
    使用 MD5 算法计算消息内容的哈希值，用于冷却管理。
    相同的消息内容会产生相同的哈希值，从而在冷却期内被识别为同一消息。
    
    Args:
        content: 消息内容字符串
        
    Returns:
        str: 十六进制格式的 MD5 哈希值
        
    Example:
        >>> _get_content_hash("你好")
        '7eca689f0d3389d9dea66ae112e5cfd7'
        >>> _get_content_hash("你好")  # 相同内容产生相同哈希
        '7eca689f0d3389d9dea66ae112e5cfd7'
    """
    return hashlib.md5(content.encode('utf-8')).hexdigest()

def _is_valid_message(content: str, sender_id: str, bot_id: str) -> bool:
    """
    验证消息是否有效
    
    检查消息是否满足复读的基本条件：
    1. 消息内容非空且不仅包含空白字符
    2. 消息不是来自机器人自身
    
    Args:
        content: 消息内容字符串
        sender_id: 发送者 ID
        bot_id: 机器人 ID
        
    Returns:
        bool: 消息有效返回 True，否则返回 False
        
    Example:
        >>> _is_valid_message("你好", "user123", "bot456")
        True
        >>> _is_valid_message("", "user123", "bot456")
        False
        >>> _is_valid_message("   ", "user123", "bot456")
        False
        >>> _is_valid_message("你好", "bot456", "bot456")
        False
    
    Requirements:
        - 1.3: 消息内容为空或仅包含空白字符时应被忽略
        - 1.4: 消息来自机器人自身时应被忽略
    """
    # 检查消息非空且不仅包含空白字符
    if not content or not content.strip():
        return False
    
    # 检查消息不是来自机器人自身
    if sender_id == bot_id:
        return False
    
    return True


# ---------- 事件处理器类 ----------
class RepeatEventHandler(BaseEventHandler):
    """
    复读事件处理器
    
    负责检测并复读群聊中的重复消息。当连续出现 3 条相同消息（来自至少 2 个不同用户）
    且不在冷却期内时，机器人会发送相同内容进行复读。
    
    核心功能：
    - 消息队列管理：维护最近 3 条消息的滑动窗口
    - 重复检测：识别连续相同的消息模式
    - 防刷屏：确保消息来自多个不同用户
    - 冷却管理：防止短时间内重复复读相同内容
    - 防模仿：检测并回应用户模仿机器人的行为（可选）
    
    Requirements:
        - 8.1: 继承 BasePlugin 并实现所有必需方法
        - 8.2: 在 get_plugin_components 中返回所有事件处理器
    """
    
    # 事件类型：监听所有消息事件
    event_type = EventType.ON_MESSAGE
    
    # 处理器名称
    handler_name = "repeat_handler"
    
    # 处理器描述
    handler_description = "检测并复读重复消息"
    
    def __init__(self):
        """
        初始化复读事件处理器
        
        配置会通过 set_plugin_config 方法设置
        """
        super().__init__()
        
        # 消息队列：存储最近的消息 [(content, sender_id), ...]
        self.message_queue: List[Tuple[str, str]] = []
        
        # 冷却记录：存储已复读消息的哈希值和时间戳 {content_hash: timestamp}
        self.cooldown_records: Dict[str, float] = {}
        
        # 最后的机器人消息：用于防模仿功能
        self.last_bot_message: Optional[str] = None
        
        # 记录初始化日志（配置可能还未设置，所以使用默认值）
        logger.info(f"[quick-repeat] 事件处理器已初始化")
    
    def _extract_content(self, message) -> Optional[str]:
        """
        从消息对象中提取消息内容
        
        尝试从不同的字段名中提取消息内容，以兼容不同的消息对象格式。
        优先尝试 message.content，如果失败则尝试 message.text。
        
        Args:
            message: 消息对象，可能包含 content 或 text 字段
            
        Returns:
            Optional[str]: 提取成功返回消息内容字符串，失败返回 None
            
        Example:
            >>> msg1 = type('obj', (object,), {'content': '你好'})()
            >>> handler._extract_content(msg1)
            '你好'
            >>> msg2 = type('obj', (object,), {'text': '你好'})()
            >>> handler._extract_content(msg2)
            '你好'
            >>> msg3 = type('obj', (object,), {})()
            >>> handler._extract_content(msg3)
            None
        
        Requirements:
            - 7.3: 支持从 message.content 或 message.text 获取消息内容
            - 7.5: 消息内容提取失败时安全跳过该消息
        """
        try:
            # 优先尝试从 message.content 获取
            if hasattr(message, 'content') and message.content is not None:
                return str(message.content)
            
            # 备选：尝试从 message.text 获取
            if hasattr(message, 'text') and message.text is not None:
                return str(message.text)
            
            # 两个字段都不存在或都为 None
            return None
            
        except Exception as e:
            # 捕获任何异常，确保不影响其他处理器
            logger.warning(f"[quick-repeat] 消息内容提取异常: {e}")
            return None
    
    def _extract_sender_id(self, message) -> Optional[str]:
        """
        从消息对象中提取发送者 ID
        
        尝试从不同的字段名中提取发送者 ID，以兼容不同的消息对象格式。
        优先尝试 message.sender_id，如果失败则尝试 message.user_id。
        
        Args:
            message: 消息对象，可能包含 sender_id 或 user_id 字段
            
        Returns:
            Optional[str]: 提取成功返回发送者 ID 字符串，失败返回 None
            
        Example:
            >>> msg1 = type('obj', (object,), {'sender_id': 'user123'})()
            >>> handler._extract_sender_id(msg1)
            'user123'
            >>> msg2 = type('obj', (object,), {'user_id': 'user456'})()
            >>> handler._extract_sender_id(msg2)
            'user456'
            >>> msg3 = type('obj', (object,), {})()
            >>> handler._extract_sender_id(msg3)
            None
        
        Requirements:
            - 7.4: 支持从 message.sender_id 或 message.user_id 获取发送者 ID
            - 7.5: 发送者 ID 提取失败时安全跳过该消息
        """
        try:
            # 优先尝试从 message.sender_id 获取
            if hasattr(message, 'sender_id') and message.sender_id is not None:
                return str(message.sender_id)
            
            # 备选：尝试从 message.user_id 获取
            if hasattr(message, 'user_id') and message.user_id is not None:
                return str(message.user_id)
            
            # 两个字段都不存在或都为 None
            return None
            
        except Exception as e:
            # 捕获任何异常，确保不影响其他处理器
            logger.warning(f"[quick-repeat] 发送者ID提取异常: {e}")
            return None
    
    def _update_queue(self, content: str, sender_id: str) -> None:
        """
        更新消息队列
        
        将新消息添加到队列末尾，并保持队列大小不超过 QUEUE_SIZE（3）。
        使用滑动窗口机制，当队列满时自动移除最旧的消息。
        
        Args:
            content: 消息内容字符串
            sender_id: 发送者 ID 字符串
            
        Example:
            >>> handler.message_queue = []
            >>> handler._update_queue("消息1", "user1")
            >>> handler.message_queue
            [("消息1", "user1")]
            >>> handler._update_queue("消息2", "user2")
            >>> handler._update_queue("消息3", "user3")
            >>> handler.message_queue
            [("消息1", "user1"), ("消息2", "user2"), ("消息3", "user3")]
            >>> handler._update_queue("消息4", "user4")  # 队列满，移除最旧的
            >>> handler.message_queue
            [("消息2", "user2"), ("消息3", "user3"), ("消息4", "user4")]
        
        Requirements:
            - 1.1: 维护消息队列以检测连续重复消息
        """
        # 添加新消息到队列末尾
        self.message_queue.append((content, sender_id))
        
        # 保持队列大小不超过 QUEUE_SIZE
        # 如果队列长度超过限制，移除最旧的消息（队列头部）
        if len(self.message_queue) > QUEUE_SIZE:
            self.message_queue.pop(0)
    
    def _detect_repeat(self) -> bool:
        """
        检测是否出现重复消息模式
        
        检查消息队列中是否有连续 3 条相同的消息。
        只有当队列长度等于 QUEUE_SIZE（3）且所有消息内容完全相同时，才返回 True。
        
        Returns:
            bool: 检测到重复模式返回 True，否则返回 False
            
        Example:
            >>> handler.message_queue = [("你好", "user1"), ("你好", "user2"), ("你好", "user3")]
            >>> handler._detect_repeat()
            True
            >>> handler.message_queue = [("你好", "user1"), ("你好", "user2")]
            >>> handler._detect_repeat()
            False
            >>> handler.message_queue = [("你好", "user1"), ("你好", "user2"), ("再见", "user3")]
            >>> handler._detect_repeat()
            False
        
        Requirements:
            - 1.1: 群聊中出现连续 3 条相同消息时识别为重复消息
        """
        # 检查队列长度是否等于 QUEUE_SIZE（3）
        if len(self.message_queue) != QUEUE_SIZE:
            return False
        
        # 提取所有消息内容
        contents = [content for content, _ in self.message_queue]
        
        # 检查所有内容是否相同
        # 使用 set 去重，如果去重后只有 1 个元素，说明所有内容相同
        return len(set(contents)) == 1
    
    def _check_spam(self) -> bool:
        """
        检查是否为单用户刷屏
        
        防止单个用户通过连续发送相同消息触发复读。
        检查消息队列中的发送者是否来自至少 2 个不同的用户。
        如果所有消息都来自同一用户，或者只有 1 个不同用户，则视为刷屏。
        
        Returns:
            bool: 是刷屏返回 True，不是刷屏返回 False
            
        Example:
            >>> handler.message_queue = [("你好", "user1"), ("你好", "user1"), ("你好", "user1")]
            >>> handler._check_spam()
            True  # 单用户，是刷屏
            >>> handler.message_queue = [("你好", "user1"), ("你好", "user2"), ("你好", "user1")]
            >>> handler._check_spam()
            False  # 2个不同用户，不是刷屏
            >>> handler.message_queue = [("你好", "user1"), ("你好", "user2"), ("你好", "user3")]
            >>> handler._check_spam()
            False  # 3个不同用户，不是刷屏
            >>> handler.message_queue = []
            >>> handler._check_spam()
            True  # 消息不足，视为刷屏
        
        Requirements:
            - 3.1: 检测到连续消息时，验证发送者是否为同一用户
            - 3.2: 连续消息全部来自同一用户时不触发复读
            - 3.3: 至少有 2 个不同用户发送相同消息时允许复读
        """
        # 检查队列是否有足够的消息
        if len(self.message_queue) < 2:
            return True  # 消息不足，视为刷屏
        
        # 提取队列中的所有发送者 ID
        sender_ids = [sid for _, sid in self.message_queue]
        
        # 计算唯一发送者数量
        unique_senders = len(set(sender_ids))
        
        # 返回是否为刷屏：少于 2 个不同用户视为刷屏
        return unique_senders < 2
    
    def _is_in_cooldown(self, content: str) -> bool:
        """
        检查消息是否在冷却期内
        
        使用消息内容的哈希值检查该消息是否在冷却期内。
        如果消息在冷却期内，则不应再次复读，以防止短时间内重复复读相同内容。
        
        Args:
            content: 消息内容字符串
            
        Returns:
            bool: 在冷却期内返回 True，不在冷却期内返回 False
            
        Example:
            >>> handler.cooldown_records = {}
            >>> handler._is_in_cooldown("你好")
            False  # 没有冷却记录，不在冷却期
            >>> handler.cooldown_records[_get_content_hash("你好")] = time.time()
            >>> handler._is_in_cooldown("你好")
            True  # 刚记录，在冷却期内
            >>> handler.cooldown_records[_get_content_hash("你好")] = time.time() - 400
            >>> handler._is_in_cooldown("你好")
            False  # 超过 300 秒，不在冷却期
        
        Requirements:
            - 2.1: 复读某条消息后，记录该消息内容和时间戳
            - 2.2: 某消息内容处于冷却期内时，跳过对该内容的复读
            - 2.3: 冷却期结束后，允许再次复读该内容
        """
        # 计算消息内容的哈希值
        content_hash = _get_content_hash(content)
        
        # 检查哈希值是否在冷却记录中
        if content_hash not in self.cooldown_records:
            return False  # 没有冷却记录，不在冷却期
        
        # 计算经过的时间（秒）
        elapsed = time.time() - self.cooldown_records[content_hash]
        
        # 从配置读取冷却时长（默认 300 秒）
        cooldown_seconds = self.get_config("repeat_config.cooldown_seconds", 300)
        
        # 判断是否在冷却期：经过时间小于冷却时长
        return elapsed < cooldown_seconds
    
    def _record_cooldown(self, content: str) -> None:
        """
        记录消息的冷却时间
        
        在复读消息后调用此方法，记录消息内容的哈希值和当前时间戳。
        这样可以防止在冷却期内重复复读相同的消息内容。
        
        Args:
            content: 消息内容字符串
            
        Example:
            >>> handler.cooldown_records = {}
            >>> handler._record_cooldown("你好")
            >>> content_hash = _get_content_hash("你好")
            >>> content_hash in handler.cooldown_records
            True
            >>> isinstance(handler.cooldown_records[content_hash], float)
            True
        
        Requirements:
            - 2.1: 复读某条消息后，记录该消息内容和时间戳
        """
        # 计算消息内容的哈希值
        content_hash = _get_content_hash(content)
        
        # 记录当前时间戳
        self.cooldown_records[content_hash] = time.time()
    
    def _check_mimic(self, content: str) -> bool:
        """
        检查是否为模仿行为
        
        检测用户是否在模仿机器人的行为。当用户发送的消息与机器人上一条消息完全相同时，
        识别为模仿行为。此功能可通过配置开关控制。
        
        Args:
            content: 用户发送的消息内容字符串
            
        Returns:
            bool: 是模仿行为返回 True，否则返回 False
            
        Example:
            >>> handler.last_bot_message = None
            >>> handler._check_mimic("你好")
            False  # 机器人还没发过消息，不是模仿
            >>> handler.last_bot_message = "你好"
            >>> handler._check_mimic("你好")
            True  # 消息与机器人上一条消息相同，是模仿
            >>> handler._check_mimic("再见")
            False  # 消息与机器人上一条消息不同，不是模仿
        
        Requirements:
            - 5.1: 防模仿功能启用时，用户发送的消息与机器人上一条消息相同时识别为模仿行为
        """
        # 从配置读取防模仿开关（默认 False）
        anti_mimic_enabled = self.get_config("anti_mimic.enabled", False)
        
        # 如果防模仿功能未启用，直接返回 False
        if not anti_mimic_enabled:
            return False
        
        # 检查机器人是否发送过消息
        if self.last_bot_message is None:
            return False
        
        # 比较用户消息与机器人上一条消息是否相同
        return content == self.last_bot_message
    
    def _get_mimic_reply(self) -> str:
        """
        获取防模仿回应消息
        
        从配置的回应消息列表中随机选择一条作为防模仿回应。
        这样可以让机器人的回应更加多样化，避免每次都使用相同的回应。
        
        Returns:
            str: 随机选择的防模仿回应消息
            
        Example:
            >>> # 假设配置中的回应列表为 ["学我说话？", "别学我~", "你在模仿我吗？"]
            >>> reply = handler._get_mimic_reply()
            >>> reply in ["学我说话？", "别学我~", "你在模仿我吗？"]
            True
        
        Requirements:
            - 5.2: 识别到模仿行为时，发送预设的回应消息
            - 5.4: 提供 anti_mimic_replies 配置项自定义回应消息列表
            - 5.5: 从回应消息列表中随机选择一条发送
        """
        # 从配置读取回应消息列表（提供默认值）
        replies = self.get_config(
            "anti_mimic.replies", 
            ["学我说话？", "别学我~", "你在模仿我吗？"]
        )
        
        # 使用 random.choice 随机选择一条回应
        return random.choice(replies)
    
    async def execute(self, message) -> Tuple[bool, bool, Optional[str], None, None]:
        """
        处理消息事件
        
        这是事件处理器的主入口方法，负责协调所有复读逻辑：
        1. 提取和验证消息字段（内容、发送者 ID）
        2. 检查消息有效性（非空、非机器人）
        3. 检查防模仿（如果启用）
        4. 更新消息队列并检测重复模式
        5. 执行防刷屏和冷却检查
        6. 发送复读消息并记录冷却
        
        Args:
            message: 消息对象，包含 content/text 和 sender_id/user_id 字段
            
        Returns:
            Tuple[bool, bool, Optional[str], None, None]:
                - continue_processing: 是否继续处理后续处理器（始终为 True）
                - should_reply: 是否需要回复（复读或防模仿时为 True）
                - reply_text: 回复内容（复读的消息内容或防模仿回应）
                - None: 保留字段
                - None: 保留字段
                
        Example:
            >>> # 正常复读场景
            >>> result = await handler.execute(message)
            >>> result
            (True, True, "你好", None, None)
            
            >>> # 跳过处理场景
            >>> result = await handler.execute(invalid_message)
            >>> result
            (True, False, None, None, None)
        
        Requirements:
            - 1.2: 识别到重复消息时发送相同内容进行复读
            - 1.5: 复读后重置连续计数
            - 2.1: 复读后记录冷却
            - 2.2: 冷却期内跳过复读
            - 3.1: 防刷屏检查
            - 5.1: 防模仿检查
            - 5.2: 防模仿回应
            - 6.2: 触发复读时输出日志
            - 7.1: 验证消息对象包含必需字段
            - 7.2: 缺少必需字段时跳过处理并记录警告
            - 8.2: 正确实现事件处理器接口
        """
        try:
            # ========== 6.2 消息提取和验证流程 ==========
            
            # 提取消息内容
            content = self._extract_content(message)
            if content is None:
                logger.warning("[quick-repeat] 消息内容提取失败")
                return True, False, None, None, None
            
            # 提取发送者 ID
            sender_id = self._extract_sender_id(message)
            if sender_id is None:
                logger.warning("[quick-repeat] 发送者ID提取失败")
                return True, False, None, None, None
            
            # 获取机器人 ID（从 message 判断）
            # 尝试多种方式获取机器人 ID
            bot_id = None
            if hasattr(message, 'is_self') and message.is_self:
                # 如果消息标记为来自自己，使用发送者 ID 作为机器人 ID
                bot_id = sender_id
            elif hasattr(message, 'bot_id'):
                bot_id = str(message.bot_id)
            elif hasattr(message, 'self_id'):
                bot_id = str(message.self_id)
            else:
                # 如果无法获取机器人 ID，使用特殊标记
                bot_id = "__bot__"
            
            # 验证消息有效性
            if not _is_valid_message(content, sender_id, bot_id):
                return True, False, None, None, None
            
            # ========== 6.3 防模仿检查流程 ==========
            
            # 检查是否为模仿行为
            if self._check_mimic(content):
                # 生成防模仿回应
                reply_text = self._get_mimic_reply()
                logger.info(f"[quick-repeat] 检测到模仿行为，回应: {reply_text}")
                # 更新最后的机器人消息
                self.last_bot_message = reply_text
                return True, True, reply_text, None, None
            
            # ========== 6.4 复读检查流程 ==========
            
            # 更新消息队列
            self._update_queue(content, sender_id)
            
            # 检测是否重复
            if not self._detect_repeat():
                # 未检测到重复，跳过处理
                return True, False, None, None, None
            
            # ========== 6.5 防刷屏和冷却检查流程 ==========
            
            # 检查是否为刷屏
            if self._check_spam():
                # 单用户刷屏，跳过复读
                return True, False, None, None, None
            
            # 检查是否在冷却期
            if self._is_in_cooldown(content):
                # 在冷却期内，跳过复读
                return True, False, None, None, None
            
            # ========== 6.6 复读发送流程 ==========
            
            # 记录冷却
            self._record_cooldown(content)
            
            # 清空消息队列
            self.message_queue.clear()
            
            # 更新最后的机器人消息
            self.last_bot_message = content
            
            # 记录日志（截断长消息）
            content_preview = content[:20] + "..." if len(content) > 20 else content
            logger.info(f"[quick-repeat] 复读: {content_preview}")
            
            # 返回复读消息
            return True, True, content, None, None
            
        except Exception as e:
            # ========== 6.1 异常处理 ==========
            # 捕获所有异常，确保不影响其他处理器
            logger.error(f"[quick-repeat] 消息处理异常: {e}")
            logger.exception(e)  # 记录完整的堆栈信息
            return True, False, None, None, None


# ---------- 插件注册（必须放在最后，保证类已定义） ----------
# ⚠️ 重要：@register_plugin 和 config_schema 必须放在文件末尾！
# 原因：装饰器执行时需要引用上面定义的所有类（EventHandler、Action 等）

@register_plugin
class QuickRepeatPlugin(BasePlugin):
    """
    quick-repeat 插件主类
    
    一个轻量级的 MaiBot 复读插件，采用"开箱即用"的设计理念。
    插件通过智能算法自动判断最佳复读时机，无需用户调整复杂的概率参数。
    
    核心特性：
    - 自动检测连续 3 条相同消息并复读
    - 智能冷却机制，防止短时间内重复复读
    - 防刷屏保护，确保消息来自多个不同用户
    - 可选的防模仿功能，检测并回应用户模仿行为
    - 最小化配置，开箱即用
    
    Requirements:
        - 8.1: 继承 BasePlugin 并实现所有必需方法
        - 8.3: 正确定义 plugin_name、enable_plugin 等元数据
        - 8.4: 在 config_schema 中定义所有配置项的类型和默认值
        - 8.5: 确保配置项按优先级排序（enabled 在前，高级配置在后）
    """
    
    # ========== 7.1 插件元数据 ==========
    
    # 插件名称（用于标识插件）
    plugin_name: str = "quick_repeat"
    
    # 是否启用插件（默认启用）
    enable_plugin: bool = True
    
    # 插件依赖（无依赖）
    dependencies: List[str] = []
    
    # Python 依赖（无额外依赖）
    python_dependencies: List[str] = []
    
    # 配置文件名（MaiBot 会自动生成）
    config_file_name: str = "config.toml"
    
    # ========== 7.2 配置模式定义 ==========
    
    # 配置模式：定义所有配置项的类型、默认值和描述
    # 配置项按优先级排序：核心开关 → 功能配置 → 高级配置
    config_schema: dict = {
        # 插件基础配置
        "plugin": {
            "enabled": ConfigField(
                type=bool,
                default=True,
                description="是否启用复读功能"
            ),
            "config_version": ConfigField(
                type=str,
                default="1.0.0",
                description="配置版本"
            ),
        },
        
        # 复读功能配置
        "repeat_config": {
            "cooldown_seconds": ConfigField(
                type=int,
                default=300,
                description="复读冷却时间（秒），防止短时间内重复复读相同内容"
            ),
        },
        
        # 防模仿功能配置（可选）
        "anti_mimic": {
            "enabled": ConfigField(
                type=bool,
                default=False,
                description="是否启用防模仿功能"
            ),
            "replies": ConfigField(
                type=list,
                default=["学我说话？", "别学我~", "你在模仿我吗？"],
                description="防模仿回应消息列表"
            ),
        },
    }
    
    # ========== 7.3 组件注册 ==========
    
    def get_plugin_components(self) -> List[Tuple[Any, Type]]:
        """
        获取插件组件列表
        
        返回插件包含的所有组件（事件处理器、动作、工具等）。
        MaiBot 框架会自动注册这些组件。
        
        Returns:
            List[Tuple[Any, Type]]: 组件信息和类型的元组列表
            
        Requirements:
            - 8.2: 在 get_plugin_components 中返回所有事件处理器
        """
        return [
            # 注册复读事件处理器
            (RepeatEventHandler.get_handler_info(), RepeatEventHandler),
        ]
