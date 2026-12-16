"""工具版本信息。每次打包发版时递增 APP_VERSION。"""

APP_VERSION = "1.0.2"
BUILD_DATE = "2026-12-16"


def version_label() -> str:
    return f"v{APP_VERSION}" if not BUILD_DATE else f"v{APP_VERSION} ({BUILD_DATE})"
