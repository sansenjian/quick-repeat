"""
quick-repeat 插件 - 智能复读机器人

轻量级 MaiBot 复读插件，开箱即用，自动判断最佳复读时机。

核心功能：
- 消息队列追踪：维护最近 3 条消息的滑动窗口
- 智能冷却：基于哈希的冷却机制，避免重复复读
- 防刷屏：通过用户 ID 去重防止单用户刷屏
- 防模仿：可选功能，检测并回应用户模仿行为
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
    MaiMessages,
)

# ---------- 日志记录器 ----------
logger = get_logger("quick_repeat")

# ---------- 常量定义 ----------
DEFAULT_QUEUE_SIZE: int = 3  # 默认消息队列大小（连续 3 条相同消息触发复读）


# ---------- 工具函数 ----------
def _get_content_hash(content: str) -> str:
    """计算消息内容的 MD5 哈希值，用于冷却管理"""
    return hashlib.md5(content.encode('utf-8')).hexdigest()


def _safe_str(x) -> str:
    """安全转换为字符串"""
    return str(x) if x is not None else ""


def _dig(obj, path: str, default=None):
    """支持属性或字典路径访问"""
    cur = obj
    for seg in path.split("."):
        if cur is None:
            return default
        if hasattr(cur, seg):
            cur = getattr(cur, seg)
        elif isinstance(cur, Dict) and seg in cur:
            cur = cur[seg]
        else:
            return default
    return cur


def _first_text(*vals) -> str:
    """返回第一个非空字符串"""
    for v in vals:
        if v is None:
            continue
        s = str(v).strip()
        if s:
            return s
    return ""


def _is_valid_message(content: str, sender_id: str, bot_id: str) -> bool:
    """
    验证消息是否有效
    
    检查条件：
    1. 消息内容非空且不仅包含空白字符
    2. 消息不是来自机器人自身
    """
    if not content or not content.strip():
        return False
    
    if sender_id == bot_id:
        return False
    
    return True


# ---------- 事件处理器类 ----------
class RepeatEventHandler(BaseEventHandler):
    """
    复读事件处理器
    
    检测并复读群聊中的重复消息。当连续出现 3 条相同消息（来自至少 2 个不同用户）
    且不在冷却期内时，机器人会复读该消息。
    """
    
    event_type = EventType.ON_MESSAGE
    handler_name = "repeat_handler"
    handler_description = "检测并复读重复消息"
    
    def __init__(self):
        """初始化复读事件处理器"""
        super().__init__()
        
        # 消息队列：[(content, sender_id), ...]
        self.message_queue: List[Tuple[str, str]] = []
        
        # 冷却记录：{content_hash: timestamp}
        self.cooldown_records: Dict[str, float] = {}
        
        # 最后的机器人消息（用于防模仿）
        self.last_bot_message: Optional[str] = None
        
        # 从配置读取队列大小
        self.queue_size: int = DEFAULT_QUEUE_SIZE
        
        logger.info("[quick-repeat] 事件处理器已初始化")
    
    # ========== 消息提取方法 ==========
    
    def _extract_content(self, message: MaiMessages) -> Optional[str]:
        """从消息对象中提取消息内容"""
        try:
            # 使用 _first_text 尝试多个可能的字段
            text = _first_text(
                _dig(message, "processed_plain_text"),
                _dig(message, "message_content"),
                _dig(message, "content"),
                _dig(message, "message_base_info.content"),
                _dig(message, "raw_message"),
                _dig(message, "text"),
            )
            
            if text:
                return text
            
            logger.debug(f"[quick-repeat] 无法提取消息内容，消息对象类型: {type(message)}")
            return None
            
        except Exception as e:
            logger.warning(f"[quick-repeat] 消息内容提取异常: {e}")
            return None
    
    def _extract_sender_id(self, message: MaiMessages) -> Optional[str]:
        """从消息对象中提取发送者 ID"""
        try:
            # 使用 _first_text 尝试多个可能的字段
            user_id = _first_text(
                _dig(message, "message_base_info.user_id"),
                _dig(message, "user_id"),
                _dig(message, "ctx.user_id"),
                _dig(message, "context.user_id"),
                _dig(message, "sender_id"),
            )
            
            if user_id:
                return user_id
            
            logger.debug(f"[quick-repeat] 无法提取发送者ID，消息对象类型: {type(message)}")
            return None
            
        except Exception as e:
            logger.warning(f"[quick-repeat] 发送者ID提取异常: {e}")
            return None
    
    # ========== 消息队列管理 ==========
    
    def _update_queue(self, content: str, sender_id: str) -> None:
        """更新消息队列（滑动窗口，保持最近 N 条消息）"""
        # 动态获取队列大小
        self.queue_size = self.get_config("repeat_config.repeat_count", DEFAULT_QUEUE_SIZE)
        
        self.message_queue.append((content, sender_id))
        
        if len(self.message_queue) > self.queue_size:
            self.message_queue.pop(0)
    
    def _detect_repeat(self) -> bool:
        """检测是否出现重复消息模式（连续 N 条相同消息）"""
        if len(self.message_queue) != self.queue_size:
            return False
        
        contents = [content for content, _ in self.message_queue]
        return len(set(contents)) == 1
    
    def _check_spam(self) -> bool:
        """检查是否为单用户刷屏（需要至少 2 个不同用户）"""
        # 检查是否启用单用户检测
        check_single_user = self.get_config("repeat_config.check_single_user", True)
        
        if not check_single_user:
            # 如果禁用单用户检测，则不进行刷屏检查
            return False
        
        if len(self.message_queue) < 2:
            return True
        
        sender_ids = [sid for _, sid in self.message_queue]
        unique_senders = len(set(sender_ids))
        
        return unique_senders < 2
    
    # ========== 冷却管理 ==========
    
    def _is_in_cooldown(self, content: str) -> bool:
        """检查消息是否在冷却期内"""
        content_hash = _get_content_hash(content)
        
        if content_hash not in self.cooldown_records:
            return False
        
        elapsed = time.time() - self.cooldown_records[content_hash]
        cooldown_seconds = self.get_config("repeat_config.cooldown_seconds", 300)
        
        return elapsed < cooldown_seconds
    
    def _record_cooldown(self, content: str) -> None:
        """记录消息的冷却时间"""
        content_hash = _get_content_hash(content)
        self.cooldown_records[content_hash] = time.time()
    
    # ========== 防模仿功能 ==========
    
    def _check_mimic(self, content: str) -> bool:
        """检查是否为模仿行为（用户消息与机器人上一条消息相同）"""
        anti_mimic_enabled = self.get_config("anti_mimic.enabled", False)
        
        if not anti_mimic_enabled:
            return False
        
        if self.last_bot_message is None:
            return False
        
        return content == self.last_bot_message
    
    def _get_mimic_reply(self) -> str:
        """从配置的回应列表中随机选择一条防模仿回应"""
        replies = self.get_config(
            "anti_mimic.replies", 
            ["学我说话？", "别学我~", "你在模仿我吗？"]
        )
        return random.choice(replies)
    
    async def execute(self, message: MaiMessages | None) -> Tuple[bool, bool, Optional[str], None, None]:
        """
        处理消息事件（主入口）
        
        处理流程：
        1. 提取和验证消息字段
        2. 检查防模仿
        3. 更新队列并检测重复
        4. 执行防刷屏和冷却检查
        5. 发送复读消息
        """
        try:
            # 检查消息是否为 None
            if message is None:
                logger.debug("[quick-repeat] 消息为 None，跳过处理")
                return True, False, None, None, None
            
            # 调试：记录消息对象信息
            logger.debug(f"[quick-repeat] 收到消息，类型: {type(message)}")
            
            # 提取消息内容
            content = self._extract_content(message)
            if content is None:
                logger.warning(f"[quick-repeat] 消息内容提取失败，消息类型: {type(message).__name__}")
                return True, False, None, None, None
            
            # 提取发送者 ID
            sender_id = self._extract_sender_id(message)
            if sender_id is None:
                logger.warning("[quick-repeat] 发送者ID提取失败")
                return True, False, None, None, None
            
            # 检查是否是机器人自己的消息
            is_bot_message = getattr(message, "is_self", False)
            if is_bot_message:
                logger.debug("[quick-repeat] 是机器人自己的消息，跳过")
                return True, False, None, None, None
            
            # 获取机器人 ID（用于验证）
            bot_id = "__bot__"  # 默认值
            
            # 验证消息有效性
            if not _is_valid_message(content, sender_id, bot_id):
                return True, False, None, None, None
            
            # 检查防模仿
            if self._check_mimic(content):
                reply_text = self._get_mimic_reply()
                logger.info(f"[quick-repeat] 检测到模仿行为，回应: {reply_text}")
                self.last_bot_message = reply_text
                
                # 发送防模仿回应
                stream_id = getattr(message, 'chat_id', None) or getattr(message, 'stream_id', None)
                if stream_id:
                    await self.send_text(stream_id=stream_id, text=reply_text, storage_message=True)
                    return True, True, None, None, None
                else:
                    logger.error("[quick-repeat] 无法获取 stream_id，防模仿消息发送失败")
                    return True, False, None, None, None
            
            # 更新消息队列
            self._update_queue(content, sender_id)
            
            # 检测重复
            if not self._detect_repeat():
                return True, False, None, None, None
            
            # 防刷屏检查
            if self._check_spam():
                return True, False, None, None, None
            
            # 冷却检查
            if self._is_in_cooldown(content):
                return True, False, None, None, None
            
            # 记录冷却
            self._record_cooldown(content)
            
            # 清空队列
            self.message_queue.clear()
            
            # 更新最后的机器人消息
            self.last_bot_message = content
            
            # 记录日志
            content_preview = content[:20] + "..." if len(content) > 20 else content
            logger.info(f"[quick-repeat] 复读: {content_preview}")
            
            # 发送复读消息
            stream_id = getattr(message, 'chat_id', None) or getattr(message, 'stream_id', None)
            if stream_id:
                await self.send_text(stream_id=stream_id, text=content, storage_message=True)
                return True, True, None, None, None
            else:
                logger.error("[quick-repeat] 无法获取 stream_id，消息发送失败")
                return True, False, None, None, None
            
        except Exception as e:
            logger.error(f"[quick-repeat] 消息处理异常: {e}")
            logger.exception(e)
            return True, False, None, None, None


# ---------- 插件注册 ----------
@register_plugin
class QuickRepeatPlugin(BasePlugin):
    """
    quick-repeat 插件主类
    
    轻量级复读插件，开箱即用，自动判断最佳复读时机。
    """
    
    plugin_name: str = "quick_repeat"
    enable_plugin: bool = True
    dependencies: List[str] = []
    python_dependencies: List[str] = []
    config_file_name: str = "config.toml"
    
    # 配置模式：按优先级排序（核心开关 → 功能配置 → 高级配置）
    config_schema: dict = {
        "plugin": {
            "enabled": ConfigField(
                type=bool,
                default=True,
                description="是否启用复读功能"
            ),
            "config_version": ConfigField(
                type=str,
                default="1.1.0",
                description="配置版本"
            ),
        },
        "repeat_config": {
            "repeat_count": ConfigField(
                type=int,
                default=3,
                description="触发复读所需的重复消息数量",
                hint="建议设置为 2-5 之间，数值越大触发越困难"
            ),
            "check_single_user": ConfigField(
                type=bool,
                default=True,
                description="是否检测单用户刷屏",
                hint="启用后，需要至少 2 个不同用户发送相同消息才会触发复读"
            ),
            "cooldown_seconds": ConfigField(
                type=int,
                default=300,
                description="复读冷却时间（秒），防止短时间内重复复读相同内容",
                hint="0 表示无冷却时间"
            ),
        },
        "anti_mimic": {
            "enabled": ConfigField(
                type=bool,
                default=False,
                description="是否启用防模仿功能(未进行测试)"
            ),
            "replies": ConfigField(
                type=list,
                default=["学我说话？", "别学我~", "你在模仿我吗？"],
                description="防模仿回应消息列表",
                item_type="string",
                hint="当用户模仿机器人时，随机选择一条回应"
            ),
        },
    }
    
    def get_plugin_components(self) -> List[Tuple[Any, Type]]:
        """获取插件组件列表"""
        return [
            (RepeatEventHandler.get_handler_info(), RepeatEventHandler),
        ]
