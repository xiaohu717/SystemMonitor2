OS_TYPES = {"windows": "Windows", "linux": "Linux"}
CONNECTION_TYPES = {
    "ssh": "SSH",
    "winrm": "WinRM",
    "rdp": "RDP（Windows 远程桌面）",
    "local": "本机简单模式（Local）",
    "agent": "检测代理（Agent）",
}
AUTH_TYPES = {"password": "密码", "private_key": "私钥", "none": "无需认证"}
ENVIRONMENTS = {
    "production": "生产环境",
    "staging": "预发布环境",
    "testing": "测试环境",
    "development": "开发环境",
}
CHANGE_TYPES = {"added": "新增", "modified": "修改", "deleted": "删除"}
AUTHORIZATION_STATUSES = {
    "authorized": "已授权",
    "unauthorized": "疑似未经授权",
    "pending": "待确认",
}
SESSION_STATUSES = {"active": "变更中", "stabilizing": "观察中", "stable": "已稳定"}
ALERT_TYPES = {
    "unauthorized_change": "疑似未经授权变更",
    "pending_confirmation": "变更待确认",
    "detection_failed": "检测失败",
}
ALERT_STATUSES = {"open": "待处理", "acknowledged": "已确认", "resolved": "已解决"}
ALERT_SEVERITIES = {"high": "高", "medium": "中", "low": "低"}
SYSTEM_STATUSES = {
    "normal": "检测正常",
    "authorized": "已授权变更",
    "pending": "待检测",
    "unauthorized": "疑似未经授权",
    "pending_confirmation": "待确认",
    "failed": "检测失败",
    "disabled": "监控已停用",
}
NOTIFICATION_CHANNELS = {"email": "Email", "teams": "Microsoft Teams"}
NOTIFICATION_STATUSES = {"sent": "已发送", "failed": "发送失败", "skipped": "未发送（未配置）"}

DEFAULT_INCLUDE_PATTERNS = ["*.exe", "*.dll", "*.py", "*.jar", "*.so"]
DEFAULT_EXCLUDE_PATTERNS = ["logs/**", "temp/**", "cache/**", "__pycache__/**"]