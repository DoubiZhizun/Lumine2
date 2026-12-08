"""Public configuration only; credentials are read separately from the environment."""
from dataclasses import asdict, dataclass
import json
import math
from pathlib import Path
from urllib.parse import urlsplit


@dataclass(frozen=True)
class PlannerConfig:
    api_url: str = "https://api.deepseek.com/responses"
    model: str = "deepseek-flash"
    reasoning_effort: str = "none"
    max_output_tokens: int = 1536
    interval_seconds: float = 4.0
    sample_seconds: float = 1.0
    request_timeout_seconds: float = 12.0
    max_frame_age_seconds: float = 2.0
    max_result_age_seconds: float = 12.0
    refresh_observations: int = 40
    actor_instruction_mode: str = "thought_prefix"
    actor_mode: str = "external"
    decision_mode: str = "visual"
    observation_mode: str = "visual"
    ocr_url: str = ""
    ocr_socket: str = ""
    ocr_timeout_seconds: float = 2.0
    ocr_max_age_seconds: float = 6.0
    ocr_history_limit: int = 4
    belief_limit: int = 24
    actor_thought_limit: int = 6
    actor_thought_text_chars: int = 1000
    retry_max_interval_seconds: float = 60.0
    actor_stall_timeout_seconds: float = 20.0
    startup_timeout_seconds: float = 30.0
    recent_seconds: float = 30.0
    recent_rounds: int = 8
    episode_limit: int = 12
    memory_limit: int = 8
    memory_capacity: int = 1000
    context_text_bytes: int = 18000
    image_limit: int = 3
    round_limit: int = 3000
    artifact_bytes: int = 4 * 1024**3
    database_bytes: int = 512 * 1024**2
    runtime_hours: float = 24.0
    consecutive_failure_limit: int = 3
    host: str = "127.0.0.1"
    port: int = 8765
    max_subscribers: int = 8
    fault_event_url: str = ""

    def __post_init__(self):
        integer_fields = ("max_output_tokens", "refresh_observations", "recent_rounds",
                          "episode_limit", "memory_limit", "memory_capacity", "context_text_bytes",
                          "image_limit", "round_limit", "artifact_bytes", "database_bytes",
                          "consecutive_failure_limit", "max_subscribers", "belief_limit",
                          "actor_thought_limit", "actor_thought_text_chars", "ocr_history_limit")
        for name in integer_fields:
            value = getattr(self, name)
            if type(value) is not int or value <= 0:
                raise ValueError(f"{name} must be a positive integer")
        for name in ("interval_seconds", "sample_seconds", "request_timeout_seconds",
                     "max_frame_age_seconds", "max_result_age_seconds",
                     "recent_seconds", "runtime_hours", "actor_stall_timeout_seconds", "startup_timeout_seconds",
                     "ocr_timeout_seconds", "ocr_max_age_seconds"):
            value = getattr(self, name)
            if isinstance(value, bool) or not isinstance(value, (int, float)) or not math.isfinite(value) or value <= 0:
                raise ValueError(f"{name} must be finite and positive")
        if self.reasoning_effort not in {"none", "low", "high", "max"}:
            raise ValueError("Unsupported reasoning_effort")
        if self.actor_instruction_mode not in {"thought_prefix", "system_goal", "user_plan"}:
            raise ValueError("actor_instruction_mode must be thought_prefix, system_goal or user_plan")
        if self.actor_mode not in {'instant', 'adaptive', 'external'}:
            raise ValueError('actor_mode must be instant, adaptive or external')
        if self.decision_mode not in {'visual', 'stateful', 'workspace'}:
            raise ValueError('decision_mode must be visual, stateful or workspace')
        if self.decision_mode in {'stateful','workspace'} and self.actor_mode != 'adaptive':
            raise ValueError('cognition decisions require adaptive actor')
        if self.decision_mode == 'workspace' and self.reasoning_effort != 'none':
            raise ValueError('workspace decisions require reasoning_effort=none')
        if self.observation_mode not in {'visual','ocr'}:
            raise ValueError('observation_mode must be visual or ocr')
        if self.observation_mode == 'ocr' and (self.decision_mode not in {'stateful','workspace'} or not (self.ocr_url or self.ocr_socket)):
            raise ValueError('OCR observations require cognition and an OCR endpoint')
        if self.ocr_socket and (not isinstance(self.ocr_socket,str) or not Path(self.ocr_socket).is_absolute() or '\x00' in self.ocr_socket):
            raise ValueError('ocr_socket must be an absolute local socket path')
        if self.ocr_history_limit > 8:
            raise ValueError('ocr_history_limit must be <= 8')
        if self.actor_instruction_mode == 'thought_prefix' and self.actor_mode not in {'adaptive','external'}:
            raise ValueError('thought_prefix requires SASH reasoning history')
        if self.actor_mode=='external' and self.actor_instruction_mode!='thought_prefix':
            raise ValueError('external actor mode requires thought_prefix injection')
        if (isinstance(self.retry_max_interval_seconds, bool) or
                not isinstance(self.retry_max_interval_seconds, (int, float)) or
                not math.isfinite(self.retry_max_interval_seconds) or
                self.retry_max_interval_seconds < self.interval_seconds):
            raise ValueError("retry_max_interval_seconds must be >= interval_seconds")
        if self.image_limit > 3 or self.context_text_bytes < 2000:
            raise ValueError("image_limit must be <= 3; context_text_bytes must be >= 2000")
        if type(self.port) is not int or not 0 <= self.port <= 65535:
            raise ValueError("Invalid HTTP port")
        if not self.host or not self.model:
            raise ValueError("host and model are required")
        for name in ("api_url", "fault_event_url", "ocr_url"):
            value = getattr(self, name)
            if not value and name in {"fault_event_url", "ocr_url"}:
                continue
            u = urlsplit(value)
            if u.scheme not in {"http", "https"} or not u.hostname or u.username or u.password or u.query or u.fragment:
                raise ValueError(f"{name} must be an HTTP(S) URL without credentials, query or fragment")
            if name == "api_url" and u.scheme != "https" and u.hostname not in {"localhost", "127.0.0.1", "::1"}:
                raise ValueError("Non-loopback model APIs require HTTPS")

    @classmethod
    def load(cls, path):
        value = json.loads(Path(path).read_text(encoding="utf-8"))
        if not isinstance(value, dict):
            raise ValueError("Planner config must be a JSON object")
        # Older deployments used these to turn strategy outcomes into faults.
        # Accept old JSON for upgrades, but never restore that stop policy.
        value.pop('repeated_failure_limit', None)
        value.pop('repeated_failure_window_seconds', None)
        old_retry=value.pop('pause_max_interval_seconds',None)
        if old_retry is not None:value.setdefault('retry_max_interval_seconds',old_retry)
        for obsolete in ('max_model_pause_seconds','replan_after_seconds','plan_ttl_seconds','min_plan_evaluation_seconds'):
            value.pop(obsolete,None)
        unknown = set(value) - set(cls.__dataclass_fields__)
        if unknown:
            raise ValueError(f"Unknown planner settings: {', '.join(sorted(unknown))}")
        return cls(**value)

    def public(self):
        return asdict(self)
