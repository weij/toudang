"""读取 douyin/.env 与环境变量，提供各模块所需配置。"""
import os
from pathlib import Path

BASE_DIR = Path(__file__).resolve().parent
WORKS_DIR = BASE_DIR / "works"
ENV_FILE = BASE_DIR / ".env"


def load_env() -> None:
    """把 douyin/.env 里的 KEY=VALUE 注入 os.environ（不覆盖已有环境变量）。"""
    if not ENV_FILE.exists():
        return
    for raw in ENV_FILE.read_text(encoding="utf-8").splitlines():
        line = raw.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        key, _, value = line.partition("=")
        os.environ.setdefault(key.strip(), value.strip().strip('"').strip("'"))


def asr_headers() -> dict:
    """火山引擎大模型录音文件识别（极速版）请求头。

    新版控制台只需 VOLC_ASR_API_KEY；旧版控制台用 VOLC_ASR_APP_ID + VOLC_ASR_ACCESS_KEY。
    """
    load_env()
    api_key = os.environ.get("VOLC_ASR_API_KEY")
    app_id = os.environ.get("VOLC_ASR_APP_ID")
    access_key = os.environ.get("VOLC_ASR_ACCESS_KEY")
    if api_key:
        return {"X-Api-Key": api_key, "X-Api-Resource-Id": "volc.bigasr.auc_turbo"}
    if app_id and access_key:
        return {
            "X-Api-App-Key": app_id,
            "X-Api-Access-Key": access_key,
            "X-Api-Resource-Id": "volc.bigasr.auc_turbo",
        }
    raise RuntimeError(
        "缺少配置：请在 douyin/.env 或环境变量中设置 VOLC_ASR_API_KEY（新版控制台），"
        "或 VOLC_ASR_APP_ID + VOLC_ASR_ACCESS_KEY（旧版控制台）"
    )


def ark_config() -> dict:
    """火山方舟（Ark）大模型配置，用于口播观点总结。"""
    load_env()
    api_key = os.environ.get("ARK_API_KEY")
    if not api_key:
        raise RuntimeError("缺少配置：请在 douyin/.env 或环境变量中设置 ARK_API_KEY")
    return {
        "base_url": os.environ.get("ARK_BASE_URL", "https://ark.cn-beijing.volces.com/api/v3").rstrip("/"),
        "api_key": api_key,
        "model": os.environ.get("ARK_MODEL", "doubao-1-5-pro-32k-250115"),
    }
